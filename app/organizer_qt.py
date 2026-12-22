#!/usr/bin/env python3
"""Organizer: muro nativo per Linux con Qt Quick (PySide6).

La grafica è in Muro.qml (animazioni, trascinamento, selezione).
Questo file porta i dati da organizer.py (tmux, database, schede, ordine),
gestisce l'attesa riconosciuta, il «riassumi e reset» e le traduzioni in i18n/.
"""
import json
import math
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QClipboard, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import organizer as org  # noqa: E402

I18N = HERE / "i18n"
CONFIG_LINGUA = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "organizer" / "lingua"
ORDINE_FILE = org.BASE / "ordine.json"
TAB_TUTTE = "Tutte"


def livello_sessione(s):
    """Livello di attenzione: 0 nessuno, 1..3 attesa crescente (5, 10, 20 minuti), 4 morta.
    È l'unica regola: badge, riquadri e avvisi la leggono da qui, non la ricalcolano nel QML."""
    if s.get("stato") == "morta":
        return 4
    if s.get("stato") == "attesa" and (s.get("attesa_min") or 0) >= 5:
        m = s["attesa_min"]
        return 3 if m >= 20 else (2 if m >= 10 else 1)
    return 0


def formatta_numero(n):
    """3704 -> '3 704' (spazio come separatore delle migliaia)."""
    return f"{int(n):,}".replace(",", " ")


def formatta_durata(minuti, unita):
    """Durata compatta: 3704 min -> '2 g 13 h 44 min'. Le unità arrivano dalle traduzioni (unit_d, unit_h, unit_min).
    I giorni e le ore compaiono solo quando servono; le ore restano se ci sono giorni."""
    m = max(0, int(minuti))
    giorni, resto = divmod(m, 1440)
    ore, min_ = divmod(resto, 60)
    parti = []
    if giorni:
        parti.append(f"{giorni} {unita['d']}")
    if ore or giorni:
        parti.append(f"{ore} {unita['h']}")
    parti.append(f"{min_} {unita['min']}")
    return " ".join(parti)


# ---- plurali: la forma si sceglie nella stessa lingua; se manca, resta la forma di base di quella lingua ----
def suffisso_plurale(lingua, n):
    n = abs(int(n))
    if lingua == "ru":
        if n % 10 == 1 and n % 100 != 11:
            return "_one"
        if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
            return "_few"
        return ""
    if lingua == "ar":
        if n == 2:
            return "_two"
        if 3 <= n <= 10:
            return "_few"
        return ""
    if lingua in ("zh", "ja"):
        return ""
    return "_one" if n == 1 else ""


# ---- riduzione del movimento: variabile d'ambiente, altrimenti l'impostazione del desktop GNOME ----
def riduci_movimento():
    forzato = os.environ.get("ORGANIZER_RIDUCI_MOVIMENTO")
    if forzato in ("0", "1"):
        return forzato == "1"
    try:
        r = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "enable-animations"],
                           capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and r.stdout.strip() == "false"


# ---- griglia: un solo calcolo dei riquadri, usato per disegno, destinazione del trascinamento, X e avvisi ----
SPAZIO_RIQUADRI = 8
ALTEZZA_MINIMA_RIQUADRO = 150   # sotto questa altezza il muro scorre invece di comprimere il testo


def layout_righe(n):
    """Quanti riquadri per riga: 1 -> [1], 2 -> [2], 3 -> [2,1], 5 -> [2,2,1], 7 -> [3,2,2]. Nessuna cella vuota."""
    if n <= 0:
        return []
    if n <= 2:
        return [n]
    righe = math.ceil(math.sqrt(n))
    base, extra = divmod(n, righe)
    return [base + (1 if i < extra else 0) for i in range(righe)]


def geometria(n, larghezza, altezza):
    """Rettangoli (x, y, w, h) dei riquadri in ordine di visualizzazione.
    Una riga con un solo riquadro, se ce n'è un'altra, prende tutta la larghezza.
    «altezza» è il totale della griglia, che può superare la finestra (allora il muro scorre)."""
    righe = layout_righe(n)
    if not righe:
        return {"riquadri": [], "altezza": 0}
    r = len(righe)
    h = max(ALTEZZA_MINIMA_RIQUADRO, (altezza - SPAZIO_RIQUADRI * (r - 1)) / r)
    riquadri, y = [], 0.0
    for cnt in righe:
        intera = cnt == 1 and r > 1
        w = larghezza if intera else (larghezza - SPAZIO_RIQUADRI * (cnt - 1)) / cnt
        for j in range(cnt):
            x = 0.0 if intera else j * (w + SPAZIO_RIQUADRI)
            riquadri.append({"x": x, "y": y, "w": w, "h": h})
        y += h + SPAZIO_RIQUADRI
    return {"riquadri": riquadri, "altezza": y - SPAZIO_RIQUADRI}

# attesa riconosciuta: se entro questo tempo non parte un comando, la sessione torna in attesa
SECONDI_PRIMA_DI_TORNARE_IN_ATTESA = 60
MINUTI_DI_RIPARTENZA = 2
# «riassumi e reset»: se Claude non finisce il riassunto entro questo tempo, si annulla
SECONDI_TIMEOUT_RESET = 900
# dopo il Stop, la trascrizione può arrivare con un attimo di ritardo: si riprova per questo tempo
SECONDI_ATTESA_TRASCRIZIONE = 20
# shell semplici: lì non si digita nulla, non sono sessioni Claude
SHELL = {"bash", "zsh", "sh", "fish", "dash", "ksh", ""}


def carica_lingue():
    lingue = {}
    for f in sorted(I18N.glob("*.json")):
        lingue[f.stem] = json.loads(f.read_text(encoding="utf-8"))
    return lingue


def lingua_iniziale(lingue):
    try:
        scelta = CONFIG_LINGUA.read_text(encoding="utf-8").strip()
        if scelta in lingue:
            return scelta
    except OSError:
        pass
    prefisso = (os.environ.get("LANG", "en") or "en")[:2].lower()
    return prefisso if prefisso in lingue else "en"


def leggi_ordine():
    try:
        with open(ORDINE_FILE, encoding="utf-8") as f:
            return [x for x in json.load(f) if isinstance(x, str)]
    except (OSError, ValueError):
        return []


def salva_ordine(lista):
    with open(ORDINE_FILE, "w", encoding="utf-8") as f:
        json.dump(lista, f, ensure_ascii=False, indent=2)


def inserisci(completa, nome, visibili, indice):
    """Mette nome nella posizione indice della lista visibile, prima del riquadro che occupa quel posto."""
    lista = [n for n in completa if n != nome]
    if indice < len(visibili):
        lista.insert(lista.index(visibili[indice]), nome)
    elif visibili:
        lista.insert(lista.index(visibili[-1]) + 1, nome)
    else:
        lista.append(nome)
    return lista


STATO_FILE = HERE / "stato_muro.json"            # posizione, scheda e zoom: alla riapertura restano uguali


def carica_stato():
    if STATO_FILE.exists():
        try:
            dati = json.loads(STATO_FILE.read_text(encoding="utf-8"))
            return dati if isinstance(dati, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


STORICO_FILE = HERE / "storico_comandi.json"   # comandi inviati dal campo del muro (Su/Giù)


def carica_storico():
    try:
        with open(STORICO_FILE, encoding="utf-8") as f:
            return [x for x in json.load(f) if isinstance(x, str)][-200:]
    except (OSError, ValueError):
        return []


class Muro(QObject):
    datiCambiati = Signal()
    nomiCambiati = Signal()
    membriCambiati = Signal()
    schedeCambiate = Signal()
    allerteCambiate = Signal()
    schedaCambiata = Signal()
    stringheCambiate = Signal()
    pendentiCambiati = Signal()
    avvisoCambiato = Signal()
    linguaCambiata = Signal()

    def __init__(self):
        super().__init__()
        self._dati = {}
        self._nomi = []      # riquadri della scheda corrente, nell'ordine di visualizzazione
        self._allerte = {}
        self._stato_iniziale = carica_stato()
        self._membri = []    # stessi nomi in ordine alfabetico (per il Repeater)
        # gruppi già noti all'avvio, così la scheda salvata non viene scartata al primo giro
        self._schede = [TAB_TUTTE] + [k for k in org.leggi_schede() if k != TAB_TUTTE]
        self._scheda = self._stato_iniziale.get("scheda") or TAB_TUTTE
        self._ordine_tutte = leggi_ordine()
        self._con = None
        self._storico = carica_storico()
        self._lingue = carica_lingue()
        self._lingua = lingua_iniziale(self._lingue)
        self._riconosciuti = {}   # nome -> {ts_ev, quando, ritorno}
        self._pannello = None     # (nome, PannelloTmux) del terminale nel muro, se aperto
        self._pendenti = {}       # nome -> {fase, sid, ev_id, pane, richiesta, inizio}: solo in memoria
        self._sessioni_viste = {}  # nome -> conversazione, dall'aggiornamento precedente
        self._chiusure_richieste = set()   # sessioni chiuse da questo muro, per distinguere le chiusure esterne
        self._avviso = ""
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.tick)

    @Property("QVariant", constant=True)
    def storico(self):
        return self._storico

    @Slot(str)
    def salvaComando(self, testo):
        """Ricorda un comando inviato dal campo, anche dopo il riavvio."""
        if not testo or (self._storico and self._storico[-1] == testo):
            return
        self._storico = (self._storico + [testo])[-200:]
        try:
            with open(STORICO_FILE, "w", encoding="utf-8") as f:
                json.dump(self._storico, f, ensure_ascii=False)
        except OSError as e:
            print("storico non salvato:", e, file=sys.stderr)

    # ---- testi ----
    def _t(self, chiave, **kw):
        riga = (self._lingue.get(self._lingua, {}).get(chiave)
                or self._lingue["en"].get(chiave) or chiave)
        return riga.format(**kw) if kw else riga

    # ---- proprietà lette da QML ----
    @Property("QVariant", notify=datiCambiati)
    def dati(self):
        return self._dati

    @Property("QVariant", notify=nomiCambiati)
    def nomi(self):
        return self._nomi

    @Property("QVariant", notify=membriCambiati)
    def membri(self):
        return self._membri

    @Property("QVariant", notify=schedeCambiate)
    def schede(self):
        return self._schede

    @Property(str, constant=True)
    def versione(self):
        return f"{org.VERSIONE} · {org.DATA_VERSIONE}"

    @Property("QVariant", constant=True)
    def statoIniziale(self):
        return self._stato_iniziale

    @Slot(str)
    def salvaStato(self, testo_json):
        """Salva lo stato della finestra (JSON dal QML). Errori di scrittura non fermano il muro."""
        try:
            dati = json.loads(testo_json)
            if isinstance(dati, dict):
                org.scrivi_atomico(STATO_FILE, json.dumps(dati, ensure_ascii=False, indent=2))
                self._stato_iniziale = dati
        except (OSError, json.JSONDecodeError):
            pass

    @Property("QVariant", notify=allerteCambiate)
    def allerte(self):
        """Per ogni scheda: n sessioni in attenzione e livello massimo."""
        return self._allerte

    @Property(str, notify=schedaCambiata)
    def scheda(self):
        return self._scheda

    @Property("QVariant", notify=stringheCambiate)
    def stringhe(self):
        return {k: self._t(k) for k in self._lingue["en"]}

    @Slot(str, int, result=str)
    def testoPlurale(self, chiave, n):
        """Testo con la forma plurale della lingua corrente; se la lingua non ha quella forma, la base della stessa lingua."""
        dizionario = self._lingue.get(self._lingua, {})
        suff = suffisso_plurale(self._lingua, n)
        riga = dizionario.get(chiave + suff) if suff else None
        if riga is None:
            riga = dizionario.get(chiave) or self._t(chiave)
        return riga.replace("{n}", str(n))

    @Slot(int, float, float, result="QVariant")
    def geometria(self, n, larghezza, altezza):
        return geometria(n, larghezza, altezza)

    @Property(bool, constant=True)
    def riduciMovimento(self):
        return riduci_movimento()

    @Property("QVariant", notify=linguaCambiata)
    def lingue(self):
        return [{"code": c, "nome": d.get("_nome", c)} for c, d in self._lingue.items()]

    @Property(str, notify=linguaCambiata)
    def lingua(self):
        return self._lingua

    @Property("QVariant", notify=pendentiCambiati)
    def pendenti(self):
        return {n: p["fase"] for n, p in self._pendenti.items()}

    @Property(str, notify=avvisoCambiato)
    def avviso(self):
        return self._avviso

    # ---- avvio e aggiornamento periodico ----
    def avvia(self):
        self.tick()
        self._timer.start(1000)

    def _avvisa(self, chiave, **kw):
        self._avviso = self._t(chiave, **kw)
        self.avvisoCambiato.emit()

    @Slot()
    def tick(self):
        try:
            if self._con is None:
                self._con = org.connetti()
            sessioni = org.stato_completo(self._con)["sessioni"]
        except Exception as e:  # tmux o database momentaneamente non disponibili
            print("aggiornamento fallito:", e, file=sys.stderr)
            self._con = None
            return
        adesso = time.time()
        self._ordine_tutte = leggi_ordine()   # l'ordine può cambiare anche fuori da qui
        for s in sessioni:
            self._correggi_attesa(s, adesso)
            self._arricchisci(s)
        presenti = [s["nome"] for s in sessioni]
        try:
            org.aggiorna_elenco_aperte(self._con, sessioni)   # P3: elenco per la riapertura dopo riavvio
        except (OSError, sqlite3.Error) as e:
            print("elenco sessioni non salvato:", e, file=sys.stderr)
        self._registra_sparite(sessioni)
        self._dati = {s["nome"]: s for s in sessioni}
        self.datiCambiati.emit()
        self._controlla_pendenti(adesso)

        schede = org.leggi_schede()
        nomi_schede = [TAB_TUTTE] + [k for k in schede if k != TAB_TUTTE]
        if nomi_schede != self._schede:
            self._schede = nomi_schede
            self.schedeCambiate.emit()
        if self._scheda not in self._schede:
            self._scheda = TAB_TUTTE
            self.schedaCambiata.emit()

        if self._scheda == TAB_TUTTE:
            pos = {n: i for i, n in enumerate(self._ordine_tutte)}
            fine = len(pos)
            visibili = sorted(presenti, key=lambda n: (pos.get(n, fine), presenti.index(n)))
        else:
            visibili = [n for n in schede.get(self._scheda, []) if n in self._dati]
        if visibili != self._nomi:
            self._nomi = visibili
            self.nomiCambiati.emit()

        allerte = {}
        for g in self._schede:
            nomi = presenti if g == TAB_TUTTE else [n for n in schede.get(g, []) if n in self._dati]
            livelli = [livello_sessione(self._dati[n]) for n in nomi if n in self._dati]
            attive = [l for l in livelli if l > 0]
            allerte[g] = {"n": len(attive), "liv": max(attive) if attive else 0, "tot": len(nomi)}
        if allerte != self._allerte:
            self._allerte = allerte
            self.allerteCambiate.emit()

        membri = sorted(presenti)
        if membri != self._membri:
            self._membri = membri
            self.membriCambiati.emit()
        self.pendentiCambiati.emit()

    def _registra_sparite(self, sessioni):
        """Una sessione scomparsa senza un comando da questo muro è una chiusura esterna: va registrata."""
        correnti = {s["nome"]: s.get("sessione") for s in sessioni}
        for nome, sid in self._sessioni_viste.items():
            if nome in correnti:
                continue
            if nome in self._chiusure_richieste:
                self._chiusure_richieste.discard(nome)     # già registrata alla richiesta
            else:
                org.registra_azione("chiusura_esterna", nome, sid, esito="scomparsa senza comando dal muro")
        self._sessioni_viste = correnti

    def _arricchisci(self, s):
        """Campi di presentazione calcolati qui: livello, durata breve, durata precisa al passaggio del mouse."""
        s["livello"] = livello_sessione(s)
        m = s.get("attesa_min") or 0
        if s.get("stato") == "attesa" and m > 0:
            u = {"d": self._t("unit_d"), "h": self._t("unit_h"), "min": self._t("unit_min")}
            s["attesa_testo"] = formatta_durata(m, u)
            s["attesa_preciso"] = self._t("wait_since") + " " + formatta_durata(m, u) + "  ·  " \
                + formatta_numero(m) + " " + self._t("unit_min")
        else:
            s["attesa_testo"] = ""
            s["attesa_preciso"] = ""

    def _correggi_attesa(self, s, adesso):
        """Riconoscimento dell'attesa: sparisce al clic; se non parte un comando, dopo 60 s torna in attesa a 2 minuti."""
        r = self._riconosciuti.get(s["nome"])
        if r is None:
            return
        if s["ultimo_evento"] != r["ts_ev"] or s["stato"] != "attesa":
            # è partito un comando o è cambiato lo stato: vale quello reale
            del self._riconosciuti[s["nome"]]
            return
        if r["ritorno"] is None:
            if adesso - r["quando"] < SECONDI_PRIMA_DI_TORNARE_IN_ATTESA:
                s["stato"] = "lavoro"
                s["attesa_min"] = 0
                return
            r["ritorno"] = adesso
        s["attesa_min"] = MINUTI_DI_RIPARTENZA + int((adesso - r["ritorno"]) / 60)

    # ---- riassumi e reset ----
    def _e_shell(self, nome):
        r = org.tmux("display-message", "-p", "-t", "=" + nome + ":", "#{pane_current_command}")
        return r.returncode != 0 or r.stdout.strip().lower() in SHELL

    def _invia(self, nome, testo):
        if self._e_shell(nome):
            return False
        org.tmux("send-keys", "-t", "=" + nome + ":", "-l", testo)
        time.sleep(0.15)   # Claude Code deve finire di leggere il testo prima dell'invio
        org.tmux("send-keys", "-t", "=" + nome + ":", "Enter")
        return True

    def _pane(self, nome):
        r = org.tmux("display-message", "-p", "-t", "=" + nome + ":", "#{pane_id}")
        return r.stdout.strip() if r.returncode == 0 else ""

    def _annulla(self, nome, p, esito, avviso=None):
        del self._pendenti[nome]
        org.registra_azione("reset_annullato", nome, p["sid"], conferma="si", esito=esito)
        if avviso:
            self._avvisa(avviso, n=nome)

    def _riassunto_pronto(self, p):
        """Testo del riassunto richiesto, o "" se non si può dimostrare (nessuna trascrizione, altro turno)."""
        return org.riassunto_del_turno(org.trascrizione_di(p["sid"]), p["richiesta"])

    def _controlla_pendenti(self, adesso):
        for nome in list(self._pendenti):
            p = self._pendenti[nome]
            s = self._dati.get(nome)
            if s is None:
                self._annulla(nome, p, "sessione chiusa prima del reset")
                continue
            if adesso - p["inizio"] > SECONDI_TIMEOUT_RESET:
                self._annulla(nome, p, "timeout", avviso="msg_timeout")
                continue
            # la conversazione e il pannello devono essere gli stessi di quando abbiamo chiesto il riassunto
            if s.get("sessione") != p["sid"] or self._pane(nome) != p["pane"]:
                self._annulla(nome, p, "conversazione o pannello cambiati")
                continue
            # il turno è finito solo se c'è un Stop della stessa conversazione dopo la nostra richiesta
            if s["stato"] != "finita" or not s.get("evento_id") or s["evento_id"] <= p["ev_id"]:
                continue
            p.setdefault("fine_visto", adesso)
            testo = self._riassunto_pronto(p)
            if not testo:
                if adesso - p["fine_visto"] < SECONDI_ATTESA_TRASCRIZIONE:
                    continue
                self._annulla(nome, p, "riassunto non verificato, /clear non inviato", avviso="msg_summary_failed")
                continue
            del self._pendenti[nome]
            self._completa_reset(nome, p, testo)

    def _completa_reset(self, nome, p, testo):
        """Salva il riassunto, poi manda /clear. Se il salvataggio fallisce, nessun /clear."""
        try:
            percorso = org.salva_riassunto(nome, p["sid"], testo)
        except OSError as e:
            print("riassunto non salvato:", e, file=sys.stderr)
            org.registra_azione("reset_non_inviato", nome, p["sid"], conferma="si", esito="riassunto non salvato")
            self._avvisa("msg_summary_failed", n=nome)
            return
        if self._invia(nome, "/clear"):
            org.registra_azione("reset_inviato", nome, p["sid"], conferma="si", esito=f"riassunto in {percorso.name}")
            self._avvisa("msg_reset_sent", n=nome)
        else:
            org.registra_azione("reset_non_inviato", nome, p["sid"], conferma="si", esito="shell o pannello non pronto")
            self._avvisa("msg_reset_not_sent", n=nome)

    def _confermati(self, nomi, verifiche):
        """Dal dialogo di conferma: tiene solo le sessioni ancora come le ha mostrate il dialogo
        (stessa conversazione e stesso pannello). Le altre non ricevono nulla."""
        if not verifiche:
            return nomi
        try:
            mostrate = json.loads(verifiche)
        except ValueError:
            return []
        ok = []
        for n in nomi:
            s = self._dati.get(n)
            m = mostrate.get(n) or {}
            if s and m.get("sid") and s.get("sessione") == m["sid"] and s.get("pannello") == m.get("pannello"):
                ok.append(n)
            else:
                org.registra_azione("conferma_scartata", n, m.get("sid"), conferma="si",
                                    esito="conversazione o pannello cambiati dopo il dialogo")
                self._avvisa("msg_changed_since_confirm", n=n)
        return ok

    @Slot(str, str)
    def riassumiEReset(self, nomi_csv, verifiche=""):
        """Chiede a ogni sessione selezionata un riassunto; il /clear arriva solo dopo, verificato."""
        scelti = self._confermati([n for n in nomi_csv.split(",") if n and n in self._dati], verifiche)
        if not scelti:
            self._avvisa("msg_none_selected")
            return
        inviati, saltati, in_attesa, sconosciute, gia = [], [], [], [], []
        for nome in scelti:
            s = self._dati[nome]
            # conversazione non associata al terminale: non si sa a chi si scrive
            if s["stato"] == "sconosciuto" or not s.get("sessione"):
                sconosciute.append(nome)
                org.registra_azione("riassunto_non_inviato", nome, None, "si", "conversazione non riconosciuta")
                continue
            if nome in self._pendenti:
                gia.append(nome)
                continue
            # una sessione in attesa aspetta una risposta: il testo verrebbe preso come risposta
            if s["stato"] == "attesa":
                in_attesa.append(nome)
                org.registra_azione("riassunto_non_inviato", nome, s["sessione"], "si", "in attesa di risposta")
                continue
            pane = self._pane(nome)
            richiesta = self._t("prompt_riassunto")
            if pane and self._invia(nome, richiesta):
                self._pendenti[nome] = {"fase": "riassunto", "sid": s["sessione"], "ev_id": s.get("evento_id") or 0,
                                        "pane": pane, "richiesta": richiesta, "inizio": time.time()}
                org.registra_azione("riassunto_richiesto", nome, s["sessione"], "si", "inviato")
                inviati.append(nome)
            else:
                saltati.append(nome)
                org.registra_azione("riassunto_non_inviato", nome, s["sessione"], "si", "shell o pannello non pronto")
        if inviati:
            self._avvisa("msg_summary_sent", n=len(inviati))
        for gruppo, chiave in ((in_attesa, "msg_in_attesa"), (saltati, "msg_skipped"),
                               (sconosciute, "msg_unknown_session"), (gia, "msg_already_pending")):
            for nome in gruppo:
                self._avviso = self._avviso + "  " + self._t(chiave, n=nome)
        if in_attesa or saltati or sconosciute or gia:
            self.avvisoCambiato.emit()
        self.tick()

    # ---- attesa riconosciuta ----
    @Slot(str)
    def riconosci(self, nome):
        s = self._dati.get(nome)
        if not s or s["stato"] != "attesa":
            return
        self._riconosciuti[nome] = {"ts_ev": s["ultimo_evento"], "quando": time.time(), "ritorno": None}
        self._avvisa("msg_ack", n=nome)
        self.tick()

    # ---- lingua e schede ----
    @Slot(str)
    def cambiaLingua(self, codice):
        if codice not in self._lingue:
            return
        self._lingua = codice
        try:
            CONFIG_LINGUA.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_LINGUA.write_text(codice, encoding="utf-8")
        except OSError as e:
            print("lingua non salvata:", e, file=sys.stderr)
        self.linguaCambiata.emit()
        self.stringheCambiate.emit()
        self.tick()

    @Slot(str)
    def scegli(self, scheda):
        if scheda in self._schede and scheda != self._scheda:
            self._scheda = scheda
            self.schedaCambiata.emit()
            self.tick()

    @Slot(str, int)
    def sposta(self, nome, indice):
        """Sposta nome nella posizione indice della scheda corrente (indice nella lista senza nome)."""
        if self._scheda == TAB_TUTTE:
            completa = list(self._nomi)
            visibili = [n for n in completa if n != nome]
            self._ordine_tutte = inserisci(completa, nome, visibili, indice)
            salva_ordine(self._ordine_tutte)
        else:
            schede = org.leggi_schede()
            tab = self._scheda
            completa = list(schede.get(tab, []))
            visibili = [n for n in completa if n in self._dati and n != nome]
            schede[tab] = inserisci(completa, nome, visibili, indice)
            org.salva_schede(schede)
        self.tick()

    @Slot(str, str)
    def scrivi(self, nome, testo):
        """Scrive una riga digitata dall'utente nella sessione (anche se è in attesa di una risposta)."""
        if nome not in self._dati or not testo:
            return
        org.tmux("send-keys", "-t", "=" + nome + ":", "-l", "--", testo)
        time.sleep(0.15)
        org.tmux("send-keys", "-t", "=" + nome + ":", "Enter")
        self.tick()

    @Slot(str, str)
    def tasto(self, nome, tasto):
        """Manda un tasto speciale, solo dall'elenco consentito."""
        if nome not in self._dati or tasto not in ("Escape", "C-c"):
            return
        org.tmux("send-keys", "-t", "=" + nome + ":", tasto)
        self.tick()

    @Slot(str, result=str)
    def nomeSessione(self, testo):
        """Il nome che avrà la sessione: gli spazi diventano «-» (vedi organizer.nome_da_testo)."""
        return org.nome_da_testo(testo)

    @Slot(str, result=str)
    def cartellaProposta(self, nome):
        """Cartella già scritta in «+ Sessione»: quella della sessione su cui si è, altrimenti l'ultima usata."""
        rel = (self._dati.get(nome) or {}).get("relativa")
        if rel is not None:
            return rel
        try:
            con = org.connetti()
            try:
                return org.ultima_cartella(con)
            finally:
                con.close()
        except sqlite3.Error:
            return ""

    @Slot(str, str, result=str)
    def nuovaSessione(self, nome, cartella):
        """Crea una sessione Claude dentro ~/dev (come «+ Sessione» della versione GTK).
        Ritorna il messaggio d'errore, o stringa vuota se è andata."""
        try:
            org.nuova_sessione(nome, cartella, esterna=False)
            if self._scheda != TAB_TUTTE:
                # la sessione nuova non sta in nessuna scheda: senza passare a «Tutte» nasce ma non si vede
                self._scheda = TAB_TUTTE
                self.schedaCambiata.emit()
            self.tick()
            return ""
        except (ValueError, subprocess.SubprocessError, OSError) as e:
            return str(e)

    # ---- pannello terminale dentro il muro (prototipo P1): un solo pannello, quello ingrandito ----
    @Slot(str, int, int, result=bool)
    def apriPannello(self, nome, colonne, righe):
        if nome not in self._dati:
            return False
        if self._pannello and self._pannello[0] == nome:
            self.ridimensionaPannello(nome, colonne, righe)
            return True
        self.chiudiPannello()
        try:
            from terminale_pty import PannelloTmux
            self._pannello = (nome, PannelloTmux(org.TMUX_SOCK, nome, max(20, colonne), max(5, righe)))
            return True
        except (RuntimeError, OSError, ImportError) as e:
            print("pannello terminale non disponibile:", e, file=sys.stderr)
            return False

    @Slot(str, str)
    def tastoPannello(self, nome, sequenza):
        if self._pannello and self._pannello[0] == nome:
            try:
                self._pannello[1].scrivi(sequenza)
            except OSError:
                self.chiudiPannello()

    @Slot(str)
    def incollaPannello(self, nome):
        if self._pannello and self._pannello[0] == nome:
            try:
                self._pannello[1].incolla(QGuiApplication.clipboard().text())
            except OSError:
                self.chiudiPannello()

    @Slot(str, int, int, int, int, result=str)
    def testoPannello(self, nome, r1, c1, r2, c2):
        if self._pannello and self._pannello[0] == nome:
            return self._pannello[1].testo(r1, c1, r2, c2)
        return ""

    @Slot(str, int, int, result="QVariant")
    def parolaPannello(self, nome, r, c):
        if self._pannello and self._pannello[0] == nome:
            return self._pannello[1].parola(r, c)
        return [c, c]

    @Slot(str, bool)
    def copia(self, testo, primaria):
        """primaria: la selezione di X11 (si incolla col tasto centrale); altrimenti gli appunti."""
        appunti = QGuiApplication.clipboard()
        if not testo or (primaria and not appunti.supportsSelection()):
            return
        appunti.setText(testo, QClipboard.Mode.Selection if primaria else QClipboard.Mode.Clipboard)

    @Slot(str, int)
    def scorriPannello(self, nome, righe):
        if self._pannello and self._pannello[0] == nome:
            self._pannello[1].scorri(righe)

    @Slot(str, result="QVariant")
    def righePannello(self, nome):
        if self._pannello and self._pannello[0] == nome:
            return self._pannello[1].righe_html()
        return []

    @Slot(str, int, int)
    def ridimensionaPannello(self, nome, colonne, righe):
        if self._pannello and self._pannello[0] == nome:
            self._pannello[1].ridimensiona(max(20, colonne), max(5, righe))

    @Slot()
    def chiudiPannello(self):
        if self._pannello:
            self._pannello[1].chiudi()
            self._pannello = None

    @Slot(str)
    def apriTerminale(self, nome):
        """Apre la sessione in una finestra di terminale vera (tmux attach): li si scrive come in una sessione normale."""
        if nome not in self._dati:
            return
        comando = ["tmux", "-L", org.TMUX_SOCK, "attach", "-t", "=" + nome]
        for terminale in (["gnome-terminal", "--"], ["x-terminal-emulator", "-e"]):
            try:
                subprocess.Popen(terminale + comando, start_new_session=True)
                return
            except FileNotFoundError:
                continue
        self._avvisa("msg_no_terminal")

    @Slot(str)
    def eliminaScheda(self, nome):
        """Toglie un gruppo dalla lista (schede.json). Le sessioni dentro restano aperte."""
        if nome == TAB_TUTTE:
            return
        dati = org.leggi_schede()
        if nome not in dati:
            return
        del dati[nome]
        tmp = org.SCHEDE_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(dati, ensure_ascii=False, indent=2))
        tmp.replace(org.SCHEDE_FILE)
        if self._scheda == nome:
            self._scheda = TAB_TUTTE
            self.schedaCambiata.emit()
        self.tick()

    @Slot(str, str)
    def chiudi(self, nomi_csv, verifiche=""):
        """Chiude (kill-session) le sessioni indicate. Il clic di conferma è fatto in QML."""
        nomi = self._confermati([n for n in nomi_csv.split(",") if n and n in self._dati], verifiche)
        if not nomi:
            self._avvisa("msg_none_selected")
            return
        for nome in nomi:
            org.registra_azione("chiusura_richiesta", nome, self._dati[nome].get("sessione"), "si", "inviato")
            self._chiusure_richieste.add(nome)
            org.tmux("kill-session", "-t", "=" + nome)
            org.dimentica_aperta(nome)   # chiusura volontaria: non si riapre da sola
            self._riconosciuti.pop(nome, None)
        self._avvisa("msg_closed", n=len(nomi))
        self.tick()


def main():
    app = QGuiApplication(sys.argv)
    muro = Muro()
    motore = QQmlApplicationEngine()
    motore.rootContext().setContextProperty("muro", muro)
    motore.load(QUrl.fromLocalFile(str(HERE / "Muro.qml")))
    if not motore.rootObjects():
        print("Muro.qml non caricato", file=sys.stderr)
        return 1
    muro.avvia()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

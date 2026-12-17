#!/usr/bin/env python3
"""Organizer nativo (GTK 3 + VTE): ogni riquadro è un terminale vero collegato a una sessione tmux.

Si scrive direttamente nel riquadro, come in gnome-terminal: niente browser, niente rete.
Schede, stati, consumi, progetti e piani vengono da organizer.py e dal suo database: sono
gli stessi della pagina web.

- Schede: linguette in alto. Trascina un riquadro nella griglia: gli altri si spostano per mostrare
  il posto esatto; oppure su una linguetta per cambiare scheda. Una linguetta su un'altra riordina le schede.
- Colori: l'intestazione dice lo stato (lavoro, stop, attesa, problemi), in ordine di gravità crescente.
- Doppio clic sulla barra di un riquadro: lo ingrandisce a tutto schermo nella finestra;
  un altro doppio clic (o "← Muro") torna al muro.
- F11: pieno schermo della finestra principale.
- Allerta: una sessione in attesa mostra un'icona grande che pulsa piano; più è vecchia l'attesa,
  più è rapida e rossa. Nessuno sfondo lampeggiante.
- Progetti: vista con una card per progetto, i suoi terminali e il piano recente.
"""
import json
import math
import os
import sys
import time

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Gtk, Pango, Vte  # noqa: E402

ROOT = os.path.expanduser("~/dev/Organizer")
sys.path.insert(0, ROOT)
import organizer as org  # noqa: E402

TUTTE = "Tutte"
SEGNAPOSTO = "__segnaposto__"
AGGIORNA_MS = 3000
ANIMA_MS = 60
DND = [Gtk.TargetEntry.new("text/plain", 0, 0)]

STILE = b"""
window { background: #15171c; color: #e6e9ef; }
.barra { background: #1d2027; border-bottom: 1px solid #2c313b; padding: 8px 12px; }
.linguetta { padding: 8px 16px 6px 16px; border-bottom: 3px solid transparent; }
.linguetta label { color: #aab2c0; font-size: 15px; font-weight: bold; }
.linguetta-attiva { border-bottom: 3px solid #5aa9ff; }
.trascinato { border: 2px solid #5aa9ff; }
.riquadro.spento { opacity: 0.45; }
.segnaposto { background-color: #2a2f37; border: 2px dashed #8a93a3; border-radius: 8px; }
.segnaposto-testo { color: #c9d1dc; font-weight: bold; }
.drop { background-color: rgba(90,169,255,0.30); box-shadow: inset 0 0 0 2px #5aa9ff; }
.linguetta.drop { background-color: #2f6ea8; }
.stato-trascino { color: #ffffff; background-color: #1f4f7a; padding: 6px 12px; font-weight: bold; }
.linguetta-attiva label { color: #ffffff; }
.titolo-app { color: #ffffff; font-weight: bold; font-size: 15px; }
.muted { color: #7d8594; font-size: 12px; }
.riquadro { background: #0f1116; border: 1px solid #2c313b; border-radius: 8px; }
.riquadro-testa { background: #1d2027; padding: 6px 10px; }
.riquadro-testa.st-lavoro { background-color: #1d3b52; }
.riquadro-testa.st-stop { background-color: #3a3f4a; }
.riquadro-testa.st-attesa { background-color: #6b4f12; }
.riquadro-testa.st-problemi { background-color: #6e1f1f; }
.nome { font-weight: bold; font-size: 15px; color: #ffffff; }
.msg { color: #9aa3b2; font-size: 12px; }
.badge { padding: 2px 9px; border-radius: 10px; font-weight: bold; font-size: 12px; }
.badge-lavoro { background: #1f3b52; color: #9fdcff; }
.badge-finita { background: #1f4a2c; color: #a8f0b8; }
.badge-attesa { background: #4d3d14; color: #ffd66b; }
.badge-morta { background: #4d1f1f; color: #ffa3a3; }
.piede { color: #7d8594; font-size: 11px; padding: 4px 10px; background: #15171c; }
.allerta-icona { background-color: rgba(15,17,22,0.9); border: 2px solid #2c313b; border-radius: 18px; padding: 12px 26px; font-weight: bold; font-size: 15pt; }
.card { background: #1b1e25; border: 1px solid #2c313b; border-radius: 10px; padding: 14px; }
.card-titolo { font-weight: bold; font-size: 16px; color: #ffffff; }
.piano { color: #c4cad4; font-size: 12px; }
.pericolo { color: #ff8a8a; }
"""

COLORE_STATO = {"lavoro": "lavoro", "finita": "finita", "attesa": "attesa", "morta": "morta"}
# intestazione del riquadro per stato, in ordine di gravità: lavoro < stop < attesa < problemi
CLASSI_TESTA = {"lavoro": "st-lavoro", "finita": "st-stop", "attesa": "st-attesa", "morta": "st-problemi"}
FONT_ZOOM = 1.25  # il terminale ingrandito usa il 125% del testo

# livello di gravità: 1 lieve (5-10 min), 2 media (10-20), 3 grave (20+), 4 sessione morta
ALLERTA = {
    1: ("#ffd66b", 2.4, 0.75),
    2: ("#ff9f40", 1.6, 0.7),
    3: ("#ff4d4d", 1.1, 0.6),
    4: ("#ff4d4d", 0.9, 0.6),
}


def livello_allerta(stato, minuti):
    if stato == "morta":
        return 4
    if stato != "attesa" or minuti < 5:
        return 0  # l'icona compare solo dopo 5 minuti di fermo
    if minuti >= 20:
        return 3
    if minuti >= 10:
        return 2
    return 1


def messaggio(testo, titolo, tipo=Gtk.MessageType.QUESTION, finestra=None):
    d = Gtk.MessageDialog(transient_for=finestra, modal=True, message_type=tipo,
                          buttons=Gtk.ButtonsType.OK_CANCEL, text=titolo)
    d.format_secondary_text(testo)
    risposta = d.run()
    d.destroy()
    return risposta == Gtk.ResponseType.OK


class Riquadro:
    """Un terminale vero collegato a una sessione tmux, con barra di stato, piede e icona d'allerta."""

    def __init__(self, app, nome):
        self.app = app
        self.nome = nome
        self.scheda = None
        self.livello = 0
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.box.get_style_context().add_class("riquadro")
        self.testa = Gtk.EventBox()
        riga = Gtk.Box(spacing=8)
        riga.get_style_context().add_class("riquadro-testa")
        self.badge = Gtk.Label()
        self.badge.get_style_context().add_class("badge")
        self.nome_lbl = Gtk.Label(xalign=0)
        self.nome_lbl.get_style_context().add_class("nome")
        self.nome_lbl.set_text(nome)
        self.msg = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.msg.get_style_context().add_class("msg")
        self.msg.set_hexpand(True)
        self.allerta = Gtk.Label()
        self.allerta.get_style_context().add_class("allerta-icona")
        self.allerta.set_no_show_all(True)
        chiudi = Gtk.Button(label="✕")
        chiudi.set_relief(Gtk.ReliefStyle.NONE)
        chiudi.set_tooltip_text("Chiudi questa sessione (chiede conferma)")
        chiudi.connect("clicked", lambda w: self.app.chiudi(self.nome))
        presa = Gtk.Label(label="⠿")
        presa.get_style_context().add_class("nome")
        presa.set_tooltip_text("Trascina da questa barra per spostare il terminale")
        self.testa.set_tooltip_text("Trascina da questa barra per spostare il terminale")
        riga.pack_start(presa, False, False, 0)
        riga.pack_start(self.badge, False, False, 0)
        riga.pack_start(self.nome_lbl, False, False, 0)
        riga.pack_start(self.msg, True, True, 0)
        riga.pack_end(chiudi, False, False, 0)
        self.riga = riga
        self.testa.add(riga)
        self.testa.set_tooltip_text("Trascina per spostare · doppio clic per ingrandire")
        self.box.pack_start(self.testa, False, False, 0)
        self.term = Vte.Terminal()
        self.term.set_scrollback_lines(3000)
        self.term.set_font(Pango.FontDescription.from_string("Monospace 10"))
        self.term.set_size_request(320, 200)
        self.term.set_hexpand(True)
        self.term.set_vexpand(True)
        self.term.connect("child-exited", lambda *a: app.chiedi_aggiornamento())
        self.term.spawn_async(
            Vte.PtyFlags.DEFAULT, None,
            ["tmux", "-L", "organizer", "attach", "-t", nome],
            None, GLib.SpawnFlags.DEFAULT, None, None, -1, None, None, None,
        )
        self.area = Gtk.Overlay()
        self.area.add(self.term)
        self.allerta.set_halign(Gtk.Align.CENTER)
        self.allerta.set_valign(Gtk.Align.CENTER)
        self.area.add_overlay(self.allerta)
        self.area.set_overlay_pass_through(self.allerta, True)  # il clic passa al terminale
        self.term.connect("button-press-event", lambda w, e: (w.grab_focus(), False)[1])
        self.term.connect("scroll-event", lambda w, e: self.app._rotella(e))
        self.box.pack_start(self.area, True, True, 0)
        self.piede = Gtk.Label(xalign=0)
        self.piede.get_style_context().add_class("piede")
        self.box.pack_start(self.piede, False, False, 0)
        self.box.set_border_width(4)
        self._trascinabile()

    def _trascinabile(self):
        self.testa.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.testa.connect("button-press-event", self._premuto)

    def _premuto(self, w, e):
        if e.type == Gdk.EventType._2BUTTON_PRESS:
            self.app.ingrandisci(self.nome)
            return True
        if e.type == Gdk.EventType.BUTTON_PRESS and e.button == 1:
            self.app._gesto_inizia(self, e)
        return False

    def scala(self, fattore):
        self.term.set_font_scale(fattore)

    def aggiorna(self, dati):
        stato = dati.get("stato", "lavoro")
        attesa = dati.get("attesa_min", 0) or 0
        self.badge.set_text(stato if stato != "attesa" else f"attesa {attesa} min")
        ctx = self.badge.get_style_context()
        for c in ("badge-lavoro", "badge-finita", "badge-attesa", "badge-morta"):
            ctx.remove_class(c)
        ctx.add_class("badge-" + COLORE_STATO.get(stato, "lavoro"))
        ctx_riga = self.riga.get_style_context()
        for c in CLASSI_TESTA.values():
            ctx_riga.remove_class(c)
        ctx_riga.add_class(CLASSI_TESTA.get(stato, "st-lavoro"))
        self.msg.set_text(dati.get("messaggio") or "")
        parti = [p for p in (
            dati.get("modello") or "",
            f"{dati['turni']} turni" if dati.get("turni") is not None else "",
            f"contesto {dati['contesto']}" if dati.get("contesto") else "",
        ) if p]
        self.piede.set_text("   ·   ".join(parti))
        self.livello = livello_allerta(stato, attesa)
        if self.livello:
            col = ALLERTA[self.livello][0]
            if self.livello < 4:
                testo = (f'<span foreground="{col}" font="48">⚠</span>  '
                         f'<span foreground="{col}" font="20" weight="bold">attesa {attesa} min</span>')
            else:
                testo = (f'<span foreground="{col}" font="48">✖</span>  '
                         f'<span foreground="{col}" font="20" weight="bold">sessione morta</span>')
            self.allerta.set_markup(testo)
            self.allerta.show()
        else:
            self.allerta.hide()
            self.allerta.set_opacity(1.0)

    def anima(self, t):
        """Pulsazione lenta dell'icona: l'opacità va su e giù, mai a scatti e mai sullo sfondo."""
        if not self.livello or not self.allerta.get_visible():
            return
        _, periodo, minimo = ALLERTA[self.livello]
        onda = (math.sin(2 * math.pi * t / periodo) + 1) / 2
        self.allerta.set_opacity(minimo + (1 - minimo) * onda)


class App:
    def __init__(self):
        self.finestra = Gtk.Window(title="Organizer")
        self.finestra.set_default_size(1440, 920)
        self.finestra.connect("destroy", lambda *a: Gtk.main_quit())
        self.finestra.connect("key-press-event", self._tasto)
        fornitore = Gtk.CssProvider()
        fornitore.load_from_data(STILE)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), fornitore,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.riquadri = {}
        self.firma = None
        self.schede = org.leggi_schede()
        self.attiva = TUTTE
        self.zoom = None
        self.vista = "muro"
        self.trascinando = False

        self.barra = Gtk.Box(spacing=2)
        self.barra.get_style_context().add_class("barra")
        self.comandi = Gtk.Box(spacing=6)
        self.contenuto = Gtk.ScrolledWindow()
        self.griglia_evb = Gtk.EventBox()
        self.griglia_evb.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.griglia_evb.connect("motion-notify-event", lambda w, e: self._gesto_muovi(e))
        self.griglia_evb.connect("button-release-event", lambda w, e: self._gesto_rilascia(e))
        self.ordine = []      # sessioni nella griglia attuale, nell'ordine in cui appaiono
        self.griglia = None   # il Gtk.Grid del muro, per riposizionare i riquadri in anteprima
        self.gesto = None     # gesto del puntatore su un riquadro: {'r', 'x0', 'y0', 'attivo'}
        self.segnaposto = Gtk.Box()
        self.segnaposto.get_style_context().add_class("segnaposto")
        self.testo_segnaposto = Gtk.Label(justify=Gtk.Justification.CENTER)
        self.testo_segnaposto.get_style_context().add_class("segnaposto-testo")
        self.testo_segnaposto.set_halign(Gtk.Align.CENTER)
        self.testo_segnaposto.set_valign(Gtk.Align.CENTER)
        self.segnaposto.pack_start(self.testo_segnaposto, True, True, 0)
        self.segnaposto.set_no_show_all(True)
        self.linguette = {}   # nome scheda -> linguetta (per capire dove si rilascia)
        self.colonne = 1
        self.geo = {}         # posizione dei riquadri all'inizio del trascinamento (non cambia durante il gesto)
        self.trascinato = None
        self.bersaglio = None  # (sessione davanti a cui si rilascia, dopo?) durante il trascinamento
        self.tipo = None       # "sessione" o "scheda": cosa si sta trascinando
        corpo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        corpo.pack_start(self.barra, False, False, 0)
        self.stato = Gtk.Label(xalign=0)
        self.stato.get_style_context().add_class("stato-trascino")
        self.stato.set_no_show_all(True)
        corpo.pack_start(self.stato, False, False, 0)
        corpo.pack_start(self.contenuto, True, True, 0)
        self.finestra.add(corpo)
        self.finestra.show_all()
        self.aggiorna()
        GLib.timeout_add(AGGIORNA_MS, self._timer)
        GLib.timeout_add(ANIMA_MS, self._anima)

    # ---- tempo e tasti ----
    def _timer(self):
        self.aggiorna()
        return True

    def _anima(self):
        t = time.time()
        for r in self.riquadri.values():
            r.anima(t)
        return True

    def _tasto(self, w, e):
        if e.keyval == Gdk.KEY_F11:
            self.schermo_intero()
            return True
        return False

    def schermo_intero(self):
        if self.finestra.get_window().get_state() & Gdk.WindowState.FULLSCREEN:
            self.finestra.unfullscreen()
        else:
            self.finestra.fullscreen()

    def chiedi_aggiornamento(self):
        GLib.idle_add(lambda: (self.aggiorna(), False)[1])

    # ---- azioni ----
    def _rotella(self, e):
        """Nella griglia la rotella scorre la griglia; ingrandito, scorre lo storico del terminale."""
        if self.zoom is not None:
            return False
        if e.direction == Gdk.ScrollDirection.UP:
            dy = -1.0
        elif e.direction == Gdk.ScrollDirection.DOWN:
            dy = 1.0
        elif e.direction == Gdk.ScrollDirection.SMOOTH:
            dy = e.delta_y
        else:
            return True
        va = self.contenuto.get_vadjustment()
        massimo = max(va.get_lower(), va.get_upper() - va.get_page_size())
        va.set_value(min(max(va.get_value() + dy * 60, va.get_lower()), massimo))
        return True

    def ingrandisci(self, nome):
        """Doppio clic su una barra: il terminale a tutto schermo nella finestra; un altro doppio clic torna al muro."""
        self.zoom = None if self.zoom == nome else nome
        self.firma = None
        self.aggiorna()

    def chiudi(self, nome):
        if not messaggio(f"La sessione «{nome}» verrà chiusa. Il terminale si chiude e la conversazione resta nello storico.",
                         f"Chiudere {nome}?", finestra=self.finestra):
            return
        try:
            org.chiudi_sessione(nome)
        except Exception as e:
            self._errore(str(e))
        self.chiedi_aggiornamento()

    def nuova(self):
        d = Gtk.Dialog(title="Nuova sessione", transient_for=self.finestra, modal=True)
        d.add_buttons("Annulla", Gtk.ResponseType.CANCEL, "Crea", Gtk.ResponseType.OK)
        area = d.get_content_area()
        area.set_spacing(8)
        area.set_border_width(12)
        area.pack_start(Gtk.Label(label="Nome (lettere, cifre, - e _)", xalign=0), False, False, 0)
        nome = Gtk.Entry()
        nome.set_activates_default(True)
        area.pack_start(nome, False, False, 0)
        area.pack_start(Gtk.Label(label="Cartella dentro ~/dev (es. ADER), vuoto per ~/dev", xalign=0), False, False, 0)
        cartella = Gtk.Entry()
        area.pack_start(cartella, False, False, 0)
        d.show_all()
        risposta = d.run()
        n, c = nome.get_text().strip(), cartella.get_text().strip()
        d.destroy()
        if risposta != Gtk.ResponseType.OK:
            return
        try:
            org.nuova_sessione(n, c, esterna=False)
        except Exception as e:
            self._errore(str(e))
            return
        self._mostra_nuova(n)

    def ripristina(self):
        try:
            _, errori = org.ripristina_tutte()
            if errori:
                self._errore("Non ripristinati: " + "; ".join(errori))
        except Exception as e:
            self._errore(str(e))
        self.chiedi_aggiornamento()

    def _errore(self, testo):
        d = Gtk.MessageDialog(transient_for=self.finestra, modal=True,
                              message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE,
                              text="Operazione non riuscita")
        d.format_secondary_text(testo)
        d.run()
        d.destroy()

    def cambia_vista(self):
        self.vista = "progetti" if self.vista == "muro" else "muro"
        self.zoom = None
        self.firma = None
        self.aggiorna()

    # ---- costruzione ----
    def aggiorna(self):
        if self.trascinando:
            return  # durante un trascinamento non si distruggono le linguette sotto il mouse
        try:
            con = org.connetti()
            sess = org.stato_completo(con)["sessioni"]
        except Exception as e:  # tmux o database temporaneamente non disponibili
            print("aggiornamento fallito:", e, file=sys.stderr)
            return
        nomi = self._ordina_tutte([s["nome"] for s in sess])
        for s in sess:
            if s["nome"] not in self.riquadri:
                self.riquadri[s["nome"]] = Riquadro(self, s["nome"])
        for n in list(self.riquadri):
            if n not in nomi:
                r = self.riquadri.pop(n)
                if r.box.get_parent():
                    r.box.get_parent().remove(r.box)
        dati = {s["nome"]: s for s in sess}
        for n, r in self.riquadri.items():
            r.aggiorna(dati.get(n, {}))
        presenti = set(nomi)
        schede = {k: [n for n in v if n in presenti] for k, v in self.schede.items()}
        gruppi = [(TUTTE, nomi)] + list(schede.items())
        firma = json.dumps([gruppi, self.zoom, self.vista])
        if firma != self.firma:
            self.firma = firma
            self._barra(gruppi)
            if self.vista == "progetti":
                self._progetti(con)
            else:
                self._muro(gruppi)
        self.finestra.set_title(f"Organizer · {len(nomi)} sessioni")

    def _ordina_tutte(self, nomi):
        """Applica l'ordine salvato in Tutte; i terminali nuovi finiscono in fondo, nel loro ordine."""
        if not hasattr(self, "ordine_tutte"):
            self.ordine_tutte = self._leggi_ordine_tutte()
        posto = {n: i for i, n in enumerate(self.ordine_tutte)}
        fine = len(self.ordine_tutte)
        return sorted(nomi, key=lambda n: posto.get(n, fine + nomi.index(n)))

    def _percorso_ordine(self):
        return os.path.join(os.path.dirname(org.__file__), "ordine.json")

    def _leggi_ordine_tutte(self):
        try:
            with open(self._percorso_ordine(), encoding="utf-8") as f:
                dati = json.load(f)
            return [x for x in dati if isinstance(x, str)]
        except (OSError, ValueError):
            return []

    def _riordina_tutte(self, nome, prima_di, dopo):
        """Sposta un terminale nell'ordine di Tutte e lo ricorda (ordine.json)."""
        lista = [n for n in self.ordine if n != nome]
        if prima_di and prima_di in lista and prima_di != nome:
            lista.insert(lista.index(prima_di) + (1 if dopo else 0), nome)
        else:
            lista.append(nome)
        self.ordine_tutte = lista
        try:
            with open(self._percorso_ordine(), "w", encoding="utf-8") as f:
                json.dump(lista, f, ensure_ascii=False, indent=2)
        except OSError as e:
            print("salvataggio ordine fallito:", e, file=sys.stderr)
        self.firma = None
        self.aggiorna()

    def _stacca(self):
        for r in self.riquadri.values():
            if r.box.get_parent():
                r.box.get_parent().remove(r.box)
        if self.contenuto.get_child():
            self.contenuto.remove(self.contenuto.get_child())

    def _barra(self, gruppi):
        for figlio in self.barra.get_children():
            self.barra.remove(figlio)
        if self.attiva not in [g[0] for g in gruppi]:
            self.attiva = TUTTE
        self.linguette = {}
        for nome, lista in gruppi:
            evb = self._linguetta(nome, len(lista))
            self.linguette[nome] = evb
            self.barra.pack_start(evb, False, False, 0)
        self.barra.pack_start(self._legenda(), False, False, 0)
        sep = Gtk.Box()
        self.barra.pack_start(sep, True, True, 0)
        if self.zoom:
            self.barra.pack_end(self._bottone("← Muro", lambda: self.ingrandisci(self.zoom)), False, False, 0)
        self.barra.pack_end(self._bottone("Schermo intero  F11", self.schermo_intero), False, False, 0)
        self.barra.pack_end(self._bottone("Progetti" if self.vista == "muro" else "Muro", self.cambia_vista), False, False, 0)
        self.barra.pack_end(self._bottone("Ripristina", self.ripristina), False, False, 0)
        self.barra.pack_end(self._bottone("+ Sessione", self.nuova), False, False, 0)
        self.barra.pack_end(self._bottone("Terminale", lambda: self._fai(org.apri_terminale)), False, False, 0)
        self.barra.show_all()

    def _bottone(self, testo, azione):
        b = Gtk.Button(label=testo)
        b.connect("clicked", lambda w: azione())
        return b

    def _legenda(self):
        l = Gtk.Label()
        l.set_margin_start(12)
        l.set_markup('<span size="small" foreground="#7d8594">gravità crescente   </span>'
                     '<span foreground="#5aa9ff">■</span> lavoro   '
                     '<span foreground="#9aa3b2">■</span> stop   '
                     '<span foreground="#ffb020">■</span> attesa   '
                     '<span foreground="#ff4d4d">■</span> problemi')
        return l

    def _muro(self, gruppi):
        self._stacca()
        lista = dict(gruppi)[self.attiva]
        if self.zoom in lista:
            lista = [self.zoom]  # ingrandito: solo quel terminale, a tutto schermo
        griglia = Gtk.Grid(column_homogeneous=True, row_homogeneous=True, column_spacing=6, row_spacing=6)
        griglia.set_border_width(6)
        self.colonne = max(1, math.ceil(math.sqrt(len(lista)))) if lista else 1
        self.griglia = griglia
        self.ordine = list(lista)
        for i, sess in enumerate(lista):
            r = self.riquadri[sess]
            r.scheda = None if self.attiva == TUTTE else self.attiva
            griglia.attach(r.box, i % self.colonne, i // self.colonne, 1, 1)
        for r in self.riquadri.values():
            r.scala(FONT_ZOOM if r.nome == self.zoom else 1.0)
        for figlio in self.griglia_evb.get_children():
            self.griglia_evb.remove(figlio)
        self.griglia_evb.add(griglia)
        self.contenuto.add(self.griglia_evb)
        self.contenuto.show_all()

    # ---- trascinamento di un terminale: la griglia si riordina sotto il puntatore ----
    def _inizio_riquadro(self, nome):
        """Si fotografa la griglia all'inizio del gesto; poi gli altri riquadri si spengono."""
        self.tipo = "sessione"
        self.trascinato = nome
        self.geo = {}
        for n in self.ordine:
            r = self.riquadri.get(n)
            if not r or not r.box.get_parent():
                continue
            origine = r.box.translate_coordinates(self.griglia_evb, 0, 0)
            if origine is None:
                continue
            self.geo[n] = (origine[0], origine[1], r.box.get_allocated_width(), r.box.get_allocated_height())
        for n in self.ordine:
            if n != nome and n in self.riquadri:
                self.riquadri[n].box.get_style_context().add_class("spento")
        self._mostra_segnaposto(nome)

    def _mostra_segnaposto(self, nome):
        if self.griglia is None:
            return
        if self.segnaposto.get_parent() is not self.griglia:
            if self.segnaposto.get_parent() is not None:
                self.segnaposto.get_parent().remove(self.segnaposto)
            self.griglia.attach(self.segnaposto, 0, 0, 1, 1)
        self.testo_segnaposto.set_text(f"«{nome}»\nrilascia qui")
        self.segnaposto.show_all()
        r = self.riquadri.get(nome)
        if r:
            r.box.hide()

    def _posto(self, x, y):
        """(sessione, dopo?) del riquadro sotto il puntatore, o del più vicino se il puntatore è nella fessura."""
        migliore, distanza = (None, False), float("inf")
        for nome, (ox, oy, larg, alt) in self.geo.items():
            if ox <= x < ox + larg and oy <= y < oy + alt:
                return nome, x > ox + larg / 2
            cx, cy = ox + larg / 2, oy + alt / 2
            d = (x - cx) ** 2 + (y - cy) ** 2
            if d < distanza:
                distanza, migliore = d, (nome, x > cx)
        return migliore

    def _posiziona(self, lista):
        """Mette i riquadri nelle celle della lista, senza ricrearli (il gesto in corso resta valido)."""
        if self.griglia is None:
            return
        for i, n in enumerate(lista):
            if n == SEGNAPOSTO:
                figlio = self.segnaposto
            else:
                r = self.riquadri.get(n)
                if not r:
                    continue
                figlio = r.box
            self.griglia.child_set_property(figlio, "left-attach", i % self.colonne)
            self.griglia.child_set_property(figlio, "top-attach", i // self.colonne)

    def _anteprima(self, nome, dopo):
        """Il segnaposto grigio mostra dove finisce la scheda; gli altri riquadri scorrono per fargli spazio."""
        base = [s for s in self.ordine if s != self.trascinato]
        if nome is None or nome == self.trascinato or nome not in base:
            i = self.ordine.index(self.trascinato) if self.trascinato in self.ordine else len(base)
        else:
            i = base.index(nome) + (1 if dopo else 0)
        self._posiziona(base[:i] + [SEGNAPOSTO] + base[i:])

    def _gesto_inizia(self, r, e):
        """Premuto su un titolo: non parte ancora nessun trascinamento, ma il puntatore è nostro."""
        self.gesto = {"r": r, "x0": e.x, "y0": e.y, "attivo": False}
        r.testa.grab_add()

    def _coordinate(self, widget, e):
        """Coordinate del puntatore relative a un widget, calcolate dallo schermo (non dal riquadro sotto il mouse)."""
        ox, oy = widget.get_window().get_origin()[1:]
        return e.x_root - ox, e.y_root - oy

    def _gesto_muovi(self, e):
        g = self.gesto
        if not g:
            return False
        r = g["r"]
        if not g["attivo"]:
            if math.hypot(e.x - g["x0"], e.y - g["y0"]) < 8:
                return True  # sotto soglia: è ancora un clic
            g["attivo"] = True
            r.box.get_style_context().add_class("trascinato")
            self._inizio_riquadro(r.nome)
            self._trascinamento(True, f"Stai spostando «{r.nome}». Rilascialo nel posto grigio della griglia "
                                      f"oppure su una linguetta di scheda.")
        gx, gy = self._coordinate(self.griglia_evb, e)
        dentro = 0 <= gx < self.griglia_evb.get_allocated_width() and 0 <= gy < self.griglia_evb.get_allocated_height()
        if not dentro:
            self.bersaglio = None
            self._posiziona(self.ordine)
            self._indica(f"«{r.nome}» fuori dalla griglia: rilascia su una linguetta, o rientra nella griglia.")
            return True
        nome, dopo = self._posto(gx, gy)
        self._aggiorna_posto(nome, dopo)
        return True

    def _aggiorna_posto(self, nome, dopo):
        if self.bersaglio == (nome, dopo):
            return  # stesso posto: niente da ridisegnare, il movimento costa quasi zero
        self.bersaglio = (nome, dopo)
        self._anteprima(nome, dopo)
        if nome is None:
            self._indica(f"Rilascia: «{self.trascinato}» nella scheda «{self.attiva}»")
        elif nome == self.trascinato:
            self._indica(f"«{self.trascinato}» resta al suo posto")
        else:
            lato = "dopo" if dopo else "prima"
            self._indica(f"Rilascia: «{self.trascinato}» va {lato} di «{nome}», nella scheda «{self.attiva}»")

    def _gesto_rilascia(self, e):
        g = self.gesto
        self.gesto = None
        if not g:
            return False
        r = g["r"]
        r.testa.grab_remove()
        if not g["attivo"]:
            return False  # era un clic: nessuno spostamento
        lingua = self._linguetta_sotto(e)
        if lingua and lingua != TUTTE and lingua != self.attiva:
            self.sposta("sessione:" + r.nome, lingua)
        elif self.bersaglio and self.bersaglio[0] is not None:
            prima, dopo = self.bersaglio
            if self.attiva == TUTTE:
                self._riordina_tutte(r.nome, prima, dopo)
            else:
                self.sposta("sessione:" + r.nome, self.attiva, prima_di=prima, dopo=dopo)
        self._trascinamento(False)
        return True

    def _linguetta_sotto(self, e):
        bx, by = self._coordinate(self.barra, e)
        for nome, evb in self.linguette.items():
            origine = evb.translate_coordinates(self.barra, 0, 0)
            if origine is None:
                continue
            ox, oy = origine
            if ox <= bx < ox + evb.get_allocated_width() and oy <= by < oy + evb.get_allocated_height():
                return nome
        return None

    def _progetti(self, con):
        self._stacca()
        griglia = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=12, row_spacing=12)
        griglia.set_border_width(12)
        for p in org.progetti(con):
            griglia.add(self._card_progetto(p))
        if not griglia.get_children():
            vuoto = Gtk.Label(label="Nessun progetto ancora.")
            vuoto.get_style_context().add_class("muted")
            griglia.add(vuoto)
        self.contenuto.add(griglia)
        self.contenuto.show_all()

    def _card_progetto(self, p):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.get_style_context().add_class("card")
        box.set_size_request(360, -1)
        titolo = Gtk.Label(label=p["nome"], xalign=0)
        titolo.get_style_context().add_class("card-titolo")
        box.pack_start(titolo, False, False, 0)
        percorso = Gtk.Label(label=p.get("relativa") or p["cartella"], xalign=0)
        percorso.get_style_context().add_class("muted")
        box.pack_start(percorso, False, False, 0)
        aperti = [t["nome"] for t in p["terminali"] if t["aperto"]]
        riga = Gtk.Label(label=("Aperti: " + ", ".join(aperti)) if aperti else "Nessun terminale aperto", xalign=0)
        riga.get_style_context().add_class("muted")
        box.pack_start(riga, False, False, 0)
        if p.get("piano"):
            for voce in p["piano"][:8]:
                ora = (voce.get("ts") or "")[11:16]
                l = Gtk.Label(label=f"{ora}  {(voce.get('testo') or '').strip()}", xalign=0,
                              wrap=True, max_width_chars=50)
                l.get_style_context().add_class("piano")
                box.pack_start(l, False, False, 0)
        else:
            l = Gtk.Label(label="Nessun piano registrato", xalign=0)
            l.get_style_context().add_class("muted")
            box.pack_start(l, False, False, 0)
        azioni = Gtk.Box(spacing=8)
        azioni.set_margin_top(8)
        azioni.pack_start(self._bottone("Apri sessione qui",
                                        lambda: self._fai(org.apri_in_cartella, p["cartella"], nuova=True)),
                          False, False, 0)
        azioni.pack_start(self._bottone("Terminale in questa cartella",
                                        lambda: self._fai(org.apri_terminale, p["cartella"])),
                          False, False, 0)
        box.pack_start(azioni, False, False, 0)
        evb = Gtk.EventBox()
        evb.set_valign(Gtk.Align.START)
        evb.add(box)
        return evb

    def _fai(self, funzione, *args, nuova=False):
        """Esegue un'azione dell'organizzatore. Se crea una sessione (nuova=True) la mostra subito, ingrandita."""
        try:
            risultato = funzione(*args)
        except Exception as e:
            self._errore(str(e))
            return
        if nuova and risultato:
            self._mostra_nuova(risultato)
        else:
            self.chiedi_aggiornamento()

    def _mostra_nuova(self, nome):
        self.vista = "muro"
        self.attiva = TUTTE
        self.zoom = nome
        self.firma = None
        self.chiedi_aggiornamento()

    def _linguetta(self, nome, n):
        evb = Gtk.EventBox()
        bx = Gtk.Box()
        bx.get_style_context().add_class("linguetta")
        if nome == self.attiva:
            bx.get_style_context().add_class("linguetta-attiva")
        bx.pack_start(Gtk.Label(label=f"{nome}  {n}"), False, False, 0)
        evb.add(bx)
        evb.connect("button-release-event", lambda w, e, k=nome: self._scegli(k))
        evb.drag_dest_set(Gtk.DestDefaults.ALL, DND, Gdk.DragAction.MOVE)
        evb.connect("drag-data-received", lambda w, c, x, y, d, i, t, k=nome: self._linguetta_ricevuta(c, d, t, k))
        if nome != TUTTE:
            evb.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, DND, Gdk.DragAction.MOVE)
            evb.connect("drag-data-get", lambda w, c, d, i, t, k=nome: d.set_text("scheda:" + k, -1))
            evb.connect("drag-begin", lambda w, c, k=nome: self._inizio_scheda(w, c, k, bx))
            evb.connect("drag-end", lambda w, c, bx=bx: self._fine_trascinamento(bx))
        evb.connect("drag-motion", lambda w, c, x, y, t, k=nome, bx=bx: self._sopra_scheda(c, t, k, bx))
        evb.connect("drag-leave", lambda w, c, t, bx=bx: bx.get_style_context().remove_class("drop"))
        return evb

    def _inizio_scheda(self, w, ctx, nome, bx):
        self.tipo = "scheda"
        self.nome_trascinato = nome
        bx.get_style_context().add_class("trascinato")
        self._trascinamento(True, f"Stai spostando la scheda «{nome}». Rilasciala su un'altra scheda per cambiare l'ordine delle schede.")
        icona = Gtk.Label(label=f" {nome} ")
        icona.get_style_context().add_class("stato-trascino")
        icona.show()
        Gtk.drag_set_icon_widget(ctx, icona, 0, 0)

    def _fine_trascinamento(self, bx):
        bx.get_style_context().remove_class("trascinato")
        self._trascinamento(False)

    def _sopra_scheda(self, ctx, t, nome, bx):
        bx.get_style_context().add_class("drop")
        if self.tipo == "scheda":
            if nome == TUTTE:
                self._indica("Le schede si riordinano solo tra le schede (non su «Tutte»).")
                Gdk.drag_status(ctx, 0, t)
            else:
                self._indica(f"Rilascia per mettere la scheda «{self.nome_trascinato}» prima di «{nome}» "
                             f"(cambia l'ordine delle linguette)")
                Gdk.drag_status(ctx, Gdk.DragAction.MOVE, t)
            return True
        if nome == TUTTE:
            self._indica("Qui non si può rilasciare: scegli una scheda specifica (Gestionale, Prova…).")
            Gdk.drag_status(ctx, 0, t)
        else:
            self._indica(f"Rilascia qui per mettere in «{nome}»")
            Gdk.drag_status(ctx, Gdk.DragAction.MOVE, t)
        return True

    def _trascinamento(self, attivo, testo=""):
        self.trascinando = attivo
        if not attivo:
            self.bersaglio = None
            self.tipo = None
            self.trascinato = None
            self.geo = {}
            for r in self.riquadri.values():
                r.box.get_style_context().remove_class("spento")
                r.box.get_style_context().remove_class("trascinato")
                r.box.show()
            if self.segnaposto.get_parent() is self.griglia:
                self.segnaposto.hide()
        if attivo:
            self.stato.set_text(testo)
            self.stato.show()
        else:
            self.stato.hide()
            self.firma = None
            self.aggiorna()

    def _indica(self, testo):
        self.stato.set_text(testo)

    def _scegli(self, nome):
        if self.trascinando:
            return
        self.attiva = nome
        self.zoom = None  # cambiando scheda si esce dall'ingrandimento
        self.firma = None
        self.aggiorna()

    def _linguetta_ricevuta(self, ctx, data, time_, nome_scheda):
        self.sposta(data.get_text() or "", None if nome_scheda == TUTTE else nome_scheda)
        Gtk.drag_finish(ctx, True, False, time_)

    def sposta(self, testo, scheda, prima_di=None, dopo=False):
        """Sposta una sessione in una scheda (prima di un'altra sessione), o riordina le schede."""
        if testo.startswith("scheda:"):
            trascinata = testo[len("scheda:"):]
            chiavi = list(self.schede.keys())
            if trascinata in chiavi and scheda and scheda in chiavi and trascinata != scheda:
                chiavi.remove(trascinata)
                chiavi.insert(chiavi.index(scheda), trascinata)
                self.schede = {k: self.schede[k] for k in chiavi}
                self._salva()
            return
        if not testo.startswith("sessione:") or scheda is None:
            return
        sess = testo[len("sessione:"):]
        if prima_di == sess:
            return  # rilasciato sopra se stesso: nessuna modifica
        for k in self.schede:
            if sess in self.schede[k]:
                self.schede[k].remove(sess)
        lista = self.schede.setdefault(scheda, [])
        if prima_di and prima_di in lista and prima_di != sess:
            lista.insert(lista.index(prima_di) + (1 if dopo else 0), sess)
        else:
            lista.append(sess)
        self._salva()

    def _salva(self):
        try:
            org.salva_schede(self.schede)
        except Exception as e:
            print("salvataggio schede fallito:", e, file=sys.stderr)
        self.firma = None
        self.aggiorna()


if __name__ == "__main__":
    App()
    Gtk.main()

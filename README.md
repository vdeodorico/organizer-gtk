# Organizer (app Linux)

Muro per gestire più sessioni di Claude Code in tmux, tutte in una finestra.

È pensata per chi usa Claude Code ogni giorno: aiuta a tenere in ordine le sessioni, a vedere i consumi di token per sessione e per progetto, a capire quando un contesto è diventato troppo grande (e quindi costoso) e quando una sessione aspetta una risposta.

Ci sono due versioni dell'app:

- **Qt (consigliata)**: `app/organizer_qt.py` + `app/Muro.qml`. Muro nativo con Qt Quick, traduzioni, riassunto e reset delle sessioni.
- **GTK (alternativa)**: `app/organizer_gtk.py`. Terminali VTE veri dentro la finestra, con ingrandimento e schede per progetto.

## Funzionalità (versione Qt)

- **Muro di riquadri**: ogni sessione tmux è un riquadro con le ultime righe del suo terminale.
- **Stato a colori** sull'intestazione: lavoro, finita, attesa, morta.
- **Attesa che cresce**: dopo 5 minuti senza risposta compare un avviso al centro del riquadro, che diventa più acceso e pulsa più in fretta a 10 e a 20 minuti. Cliccando l'avviso lo riconosci: sparisce, e se entro 60 secondi non parte un comando torna in attesa a 2 minuti.
- **Riordino per trascinamento**: trascina il riquadro dalla sua intestazione (la barra con ⠿). Il posto di rilascio è evidenziato e gli altri si spostano. L'ordine di Tutte e quello di ogni scheda sono salvati.
- **Schede**: Tutte, più le schede definite nel file delle schede.
- **Selezione e riassunto**: clic su un riquadro per selezionarlo. «Riassumi e reset» chiede a Claude un riassunto in quelle sessioni e, quando ha finito, digita `/clear` per ripartire da zero. Il primo clic arma il comando, il secondo entro 5 secondi lo invia.
- **Lingue**: 11 lingue (it, en, es, fr, de, pt, zh, ja, ru, hi, ar). Il pulsante in alto cambia lingua e la scelta viene ricordata.

## Riassunto e reset: cosa succede davvero

Il comando viene **digitato nel terminale** della sessione, come se lo scrivessi tu. Per questo:

- le sessioni **in attesa** di una risposta non ricevono nulla (il testo verrebbe preso come risposta);
- le sessioni che sembrano una shell semplice (bash, zsh…) vengono saltate;
- se Claude non finisce il riassunto entro 15 minuti, il reset viene annullato.

Usalo solo su sessioni che conosci.

Ogni richiesta è legata alla **conversazione** del terminale (non alla cartella) e al suo pannello. Il `/clear` parte solo se:

- la conversazione e il pannello sono gli stessi di quando hai chiesto il riassunto;
- la conversazione ha concluso un turno dopo la richiesta;
- la trascrizione mostra la risposta a quella richiesta, e il riassunto è salvato in `riassunti/`.

Una sessione senza conversazione associata compare come «sconosciuto» e non riceve nulla. Le sessioni avviate prima dell'installazione degli hook risultano così finché non le riavvii.

Ogni azione sulle sessioni (riassunto, reset, chiusura, chiusura esterna) finisce in `azioni.jsonl`: data, sessione, conversazione, conferma ed esito. Il testo dei comandi non viene registrato.

## Requisiti

### Comuni
- Linux con un server grafico (X11 testato; Wayland non ancora)
- Python 3.10 o successivo
- tmux 3.4 o successivo, con i riquadri di Claude Code avviati dentro tmux (socket `organizer`, vedi `organizer-tmux.sh`)

### Versione Qt
- PySide6 (`pip install -r requirements.txt`)
- su Ubuntu/Debian serve anche la libreria del plugin X: `sudo apt install libxcb-cursor0`

### Versione GTK
- PyGObject, GTK 3, VTE 2.91 (pacchetti di sistema: `gir1.2-gtk-3.0`, `gir1.2-vte-2.91`, `python3-gi`)

## Avvio

```
python3 app/organizer_qt.py     # versione Qt
python3 app/organizer_gtk.py    # versione GTK
```

## Traduzioni

I testi sono in `app/i18n/*.json`, uno per lingua. Per aggiungere o correggere una lingua vedi [CONTRIBUTING.md](CONTRIBUTING.md).

## Cosa manca e cosa non è verificato

- Il trascinamento del muro Qt funziona con il puntatore, ma gli effetti visivi (animazioni, segnaposto) sono ancora da migliorare: è il punto su cui si cerca aiuto.
- Le lingue asiatiche e l'arabo dipendono dai font installati; l'arabo non ha ancora il layout da destra a sinistra.
- Le traduzioni non sono state riviste da madrelingua.
- La versione GTK non ha il riassunto e l'attesa riconosciuta.

## Note
- Variabili utili per le prove: `ORGANIZER_HOME` (cartella dei dati) e `ORGANIZER_SOCK` (socket tmux). Il socket predefinito è `organizer`.
- Prove automatiche: `python3 -m unittest discover -s tests -v` (richiede tmux e PySide6; usa un socket e una cartella dati temporanei).

- `organizer.py` gestisce tmux, il database SQLite, le schede e l'ordine dei riquadri; entrambe le app lo usano.
- I dati personali (database, file dei token, schede) non sono nel repo: vengono creati in locale.

## Piano di sviluppo

[Priorità, prove e criteri di accettazione per il muro Qt](docs/PIANO_MIGLIORAMENTO.md). Iniziare dalla sicurezza delle operazioni sulle sessioni (P0).

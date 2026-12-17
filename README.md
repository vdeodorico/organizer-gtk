# Organizer (app Linux)

Dashboard GTK per gestire più sessioni di Claude Code in tmux, tutte in una finestra.

È pensata per chi usa Claude Code ogni giorno: aiuta a tenere in ordine le sessioni, a vedere i consumi di token per sessione e per progetto, e a capire quando un contesto è diventato troppo grande (e quindi costoso) o quando una sessione aspetta una risposta.

## Funzionalità

- **Muro di terminali**: ogni sessione tmux è un riquadro con il suo terminale vero (VTE), non un'anteprima di testo.
- **Stato a colori** sull'intestazione, in ordine di gravità crescente: lavoro, stop, attesa, problemi.
- **Avviso di attesa** sovrapposto al terminale: «⚠ attesa N min» quando Claude aspetta una risposta, «✖ sessione morta» se la sessione non esiste più.
- **Schede** (Tutte, e una per progetto) per raggruppare le sessioni.
- **Riordino per trascinamento**: trascina un terminale in un punto della griglia; gli altri si spostano in tempo reale e il posto di rilascio è evidenziato. Le schede si riordinano trascinando le linguette.
- **Apri sessione qui**: crea una nuova sessione e la apre dentro l'app, ingrandita.
- **Ingrandimento**: doppio clic su un riquadro per aprirlo a tutto schermo; «← Muro» per tornare.
- **Progetti**: vista per progetto con le sessioni e i consumi registrati (token di input, output e cache, numero di turni).
- **Consigli sui consumi**: segnala quando il contesto di una sessione supera la soglia e ti conviene ripartire, e quando si usa un modello potente con poca produzione.

## Requisiti

- Linux
- Python 3, GTK 3, VTE 2.91 (`gir1.2-vte-2.91`), PyGObject
- tmux 3.4 o successivo

## Avvio

```
python3 app/organizer_gtk.py
```

## Note

- Il backend `organizer.py` gestisce tmux, il database SQLite e le schede; l'app lo usa direttamente.
- La versione web e i dati personali non sono inclusi in questo repo.
- Il riordino con il puntatore è verificato con test automatici sull'app; il comportamento su tutti gli schermi non è ancora confermato.

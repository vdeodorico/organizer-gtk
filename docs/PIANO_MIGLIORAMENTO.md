# Piano di miglioramento – Muro Organizer (Qt)

Stato al 18/12/2026. Sincronizzato su GitHub: `vdeodorico/organizer-gtk`, `main` = `00d3368`.

## 1. Da chiudere subito (bug o incoerenze)

- **Plurale «1 sessioni»**: `confirm_close`, `confirm_summary`, `msg_closed`, `msg_summary_sent` in tutte le 11 lingue. Serve una variante al singolare (`*_one`) scelta da `tn()` quando n = 1. Non ancora applicato.
- **Gruppo «Prova» vecchio**: contiene t01–t10, già chiuse. Decisione tua: toglierlo con la X (conferma già pronta) o lasciarlo.
- **Scheda-Gestionale nascosta**: è in tmux ma non compare sul muro. Causa da cercare (filtro in `leggi_schede`/`stato_completo`).
- **Chiusura inspiegata**: t04 è sparita con il messaggio «Chiuse 1 sessioni» senza un tuo comando. Da capire se è una chiusura esterna.

## 2. Verifiche rimaste

- Cursore a mano sopra la X delle tile (modifica fatta, non vista a schermo).
- Ripristino dello zoom con input reale (ora testato solo la posizione e la dimensione).
- Avvio automatico: `~/.config/autostart/organizer-muro.desktop` non ancora provato con un vero riavvio. Le sessioni tmux non sopravvivono al riavvio: il muro ripristina solo il layout.
- Sessione BASIC in «attesa» da più di 1270 minuti: va controllata a mano.

## 3. Test

- Aggiungere ai test: X di gruppo (dialogo e annullamento), ripristino dello stato da file, file di stato isolato.
- Tenere i file di stato e di storico separati per ogni run (già fatto in `test_nuovo` e `test_storico`).

## 4. Touch screen (non pronto)

- Multi-selezione con Ctrl+clic: serve un equivalente touch (pressione lunga o modalità selezione).
- Scroll: solo rotella, manca lo scorrimento a dito sul testo delle tile.
- Campo di scrittura: serve una tastiera a schermo, oggi non configurata.
- Dimensioni: X ~15 px e pulsanti 30–36 px, sotto i 44 px delle linee guida. Da portare a 44 px.
- Nessun hardware touch qui: il test va fatto su uno schermo touch reale.

## 5. Traduzioni

- Revisione da parte di madrelingua per le 11 lingue, in particolare le frasi con il conteggio.
- Il `README` del repo pubblico non è allineato alla copia di lavoro: da decidere se riallinearlo.

## 6. Ordine proposto

1. Plurali (sezione 1).
2. Scheda-Gestionale nascosta e chiusura inspiegata: prima di qualsiasi altra modifica.
3. Verifiche di sezione 2 su schermo reale.
4. Test di sezione 3.
5. Touch (sezione 4) solo dopo un tuo sì su priorità e hardware.

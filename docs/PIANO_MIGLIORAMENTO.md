# Organizer per Linux · piano operativo per Claude Code

20 dicembre 2026 · base esaminata `8dd90a5` · **lavoro da implementare e verificare**

L’obiettivo è gestire più sessioni Claude Code in una sola finestra nativa, scrivere nel terminale giusto al primo clic e ritrovare il lavoro dopo una riapertura. Mantenere Qt Quick e tmux come base. Lasciare fuori la pagina web.

## Da dove partire

1. Parti dall’ultimo main. Leggi il README, le istruzioni del progetto e questo piano. Apri una PR per ciascuna fase, iniziando da P0. Registra nella PR le prove eseguite e i limiti rimasti.
2. Crea un ambiente di prova con socket tmux univoco, HOME temporanea, database, configurazione, cronologia e file JSON separati. Verifica che anche gli script figli usino il socket di prova. Interrompi il test se il socket coincide con quello reale.
3. Riproduci la situazione di riferimento a **1100 × 700** con tre terminali, uno in attesa, due gruppi e una riga di output lunga. Oggi resta vuoto un quarto del muro, il testo si tronca e la barra compete con le schede. Registra un prima e un dopo con dati fittizi.
4. Vietato usare sessioni personali per le prove, pubblicare schermate reali o copiare cronologie, percorsi privati, DB e configurazioni locali nel repository.

## P0 · Destinazioni e azioni irreversibili

**Rischio osservato.** Durante una prova è arrivata una richiesta di riassunto a una sessione reale. L’interfaccia ha segnalato l’invio di /clear. Il motivo di attivazione resta da individuare. Una chiusura inattesa segnalata va indagata separatamente.

- [x] In `organizer.py`, sostituire la ricerca dell’ultimo evento per sola cartella in `stato_completo` con l’identità della conversazione associata al terminale. Gestire la mancanza di associazione come stato sconosciuto. Il filtro dei nomi `scheda-*` è esplicito in `sessioni_tmux`. Verificare che escluda soltanto i contenitori interni.
- [ ] Separare focus di scrittura, selezione multipla e trascinamento. Cambiando gruppo eliminare bersagli invisibili. Il dialogo deve elencare i destinatari, avere Annulla come scelta predefinita e bloccare i clic sottostanti. Ricontrollare ID di sessione e pannello tmux alla conferma.
- [x] In `app/organizer_qt.py`, legare ogni richiesta di riassunto a conversazione, pannello e turno specifici. Consentire il reset solo dopo conferma esplicita, completamento riuscito del turno corrispondente e salvataggio locale del riassunto consultabile. Se manca una prova affidabile, fermarsi prima di /clear. Bloccare shell, processi sconosciuti, errori, timeout e richieste in attesa. Mai ripetere azioni pendenti al riavvio.
- [x] Registrare localmente data, azione, ID, conferma ed esito, senza testo dei comandi. Distinguere chiusura esterna da chiusura richiesta. La X sul gruppo conserva le sessioni in Tutte. La X sul terminale chiude soltanto quel terminale dopo conferma.

> Stato P0 voce 2 (PR «p0-focus-selezione», v0.2.1): fatto — la scrittura non cambia con Ctrl+clic; il destinatario e la selezione restano solo tra le sessioni del gruppo visibile; «Annulla» è la scelta di Invio ed Esc; alla conferma si ricontrollano conversazione e pannello mostrati nel dialogo. Da verificare con mouse e tastiera sul muro: vedi PR.
> Stato P2 (branch «p2-griglia-comandi-avvisi», v0.2.2): fatte le voci della griglia unica e delle durate. Prove: `tests/test_p2_avvisi.py` (27 test con gli altri, OK), screenshot offscreen a 1100×700 con 3, 5, 7 riquadri e 1440×900 (`tests/prova_visiva.py`), prova con eventi sintetici QTest su muro offscreen (`tests/prova_mouse.py`, 9/9). Non ancora dimostrate: mouse vero su display, 1366×768 e 1920×1080 a 100% e 125%, trascinamento animato, RTL, touch, revisione madrelingua delle traduzioni, README.

> Stato P0 (PR «p0-destinazioni-sicure»): dimostrate con `tests/test_p0_destinazioni.py` le voci 1, 3 e 4 e la chiusura esterna. Non ancora: separazione di focus, selezione e trascinamento (voce 2), e la prova di uscita con mouse reale nella finestra Linux, che resta da fare.

**Prova di uscita** — Due sessioni nella stessa cartella, nomi con prefisso comune e una terza ricreata con lo stesso nome. Provare Stop fuori ordine, doppio clic, annullamento, cambio gruppo e riavvio nel mezzo. Zero invii indesiderati. Un solo reset nella prova positiva, verificato sul destinatario isolato.

## P1 · Terminale interattivo e velocità
> Stato P1 integrazione (branch «p1-terminale-nel-muro», v0.2.4): il terminale è nel muro, sul riquadro ingrandito. Il pannello è un client tmux su PTY (`app/terminale_pty.py`); la finestra della sessione è in `window-size manual` solo finché il pannello è aperto, poi torna com'era. Provato con `tests/prova_terminale_muro.py` (QTest offscreen, 8/8): zoom, digitazione, dimensione sessione invariata, uscita con la sessione viva. Aggiunto «+ Sessione» nel menu del muro (nome e cartella dentro ~/dev, come nella versione GTK). Non ancora: clic per scrivere fuori dallo zoom, prove con incolla e tasti speciali su sessione reale, latenza con output che scorre, pannello con il Python di sistema (serve pyte nell'ambiente che avvia il muro).

Stato P1 (branch «p3-elenco-riavvio-p1-pty», v0.2.3): scelto il componente: client `tmux attach -f ignore-size` su PTY, schermo virtuale con pyte (LGPL-3.0, pura Python, installato in `~/.local/share/organizer-venv`). Prototipo in `app/terminale_pty.py`. Misura headless con `tests/prova_terminale_pty.py`, sonde sequenziali su socket isolato: mediana 1,8 ms, p95 2,0 ms, con 3, 10, 20 e 50 pannelli, nessuna sonda persa. Non ancora: integrazione in Muro.qml, clic per scrivere, attese di 150 ms, prove di tasti e incolla nella finestra, latenza con output che scorre.


- [x] Oggi `app/Muro.qml` mostra anteprime e usa `testoCampo`. Prototipare un terminale nativo integrabile con Qt, collegato a tmux tramite PTY. Valutare licenza, dipendenze, supporto Wayland/X11 e memoria prima di scegliere il componente. Mantenere le anteprime leggere per i pannelli inattivi se necessario.
- [ ] Un clic nel corpo porta il cursore lì e consente di digitare subito. Mostrare il focus anche con un contorno. Doppio clic alterna muro e zoom mantenendo focus e testo. Trascinamento solo dall’intestazione. Nessun campo separato obbligatorio. Su/Giù usano la cronologia della sessione corrente. Evitare di scrivere nuovi comandi in una cronologia globale in chiaro.
- [ ] Togliere le attese bloccanti da 150 ms e le catture sincrone dal thread grafico. Conservare l’ordine dei tasti. Aggiornare solo i riquadri cambiati. Ridimensionare il terminale quando cambia lo spazio, mantenere accessibili righe lunghe e scrollback. La rotella agisce sul pannello sotto il puntatore. Nuovo output non deve spostare chi legge righe precedenti.
- [ ] Verificare Invio, backspace, accenti, incolla, frecce, Esc, Ctrl+C, selezione testo, ritorno al fondo e passaggio rapido fra due pannelli. Provare sia shell sia Claude Code in una sessione dedicata.

**Prova di uscita** — Clic e digitazione di `dir` direttamente nel muro e in zoom. Verificare l’output nella finestra e nel pannello tmux corretto. Ripetere 30 cambi di focus senza perdita, duplicazione o invio incrociato. Con 3, 10, 20 e 50 sessioni misurare latenza tasto–eco mediana e p95, CPU e memoria a riposo e sotto carico. Obiettivo iniziale p95 sotto 50 ms su shell locale con 10 pannelli. Pubblicare le misure effettive.

## P2 · Griglia, comandi e avvisi

- [x] Usare un solo calcolo dei rettangoli per disegno, destinazione del trascinamento, X e avvisi. Con tre terminali provare due sopra e uno a tutta larghezza sotto. Con cinque e sette distribuire le righe senza buchi. Consentire scorrimento del muro quando non resta spazio leggibile.
- [ ] Durante il trascinamento mostrare la scheda sotto il puntatore, uno spazio grigio numerato e lo spostamento animato delle altre. Contenuti leggibili. Esc annulla. Verificare anche la riga incompleta, il cambio gruppo e il salvataggio dell’ordine in Tutte e nei gruppi.
- [ ] Schede in alto scorrevoli con nome, contatore e X distinta dalla presa. Cursore a mano sulla X. Spostare azioni secondarie in un menu quando manca spazio. Conservare accessibili zoom, F11, chiusura e lingua. Controllare che il bordo inferiore resti visibile.
- [x] Formattare 3 704 minuti come **2 g 13 h 44 min** in italiano. Aggiungere durata precisa al passaggio del mouse. Usare una regola comune per badge e riquadro. Provare soglie 5, 10, 20 minuti e ritorno dopo riconoscimento senza comando. Pulsare solo l’icona, rispettare la riduzione del movimento. Un clic riconosce e porta il focus al terminale.
- [ ] Correggere plurali e testi lunghi nelle 11 lingue. Verificare RTL e font. Per touch prevedere bersagli da 44 px, selezione senza Ctrl, scorrimento a dito e tastiera virtuale. Dichiarare il supporto touch solo dopo una prova su hardware.

**Prova di uscita** — Schermate a 1100 × 700, 1366 × 768 e 1920 × 1080 al 100% e 125%. Video breve di trascinamento fra righe con annullamento, rilascio, riapertura e ordine conservato. Nessun comando coperto, nessun clic sulla X interpretato come trascinamento.

## P3 · Riapertura e riavvio del PC
> Stato P3 (stesso branch): elenco delle sessioni aperte in `sessioni_aperte.json` (scrittura atomica, aggiornato solo quando tmux risponde, chiusura dal muro lo rimuove), `da_riaprire()` per riaprire una sessione per volta con `ripristina(nome)`, `salvaStato` atomico. Prove: `tests/test_p3_elenco.py` (7 test, riavvio simulato con server tmux morto). Non ancora: pulsante di riapertura nel muro, salvataggio di gruppo, ordine, titoli, zoom e posizione di lettura nell'elenco, riavvio reale del PC (non eseguibile qui).


- [ ] Alla riapertura riconnettere le sessioni vive senza duplicati. Salvare atomicamente gruppo, ordine, titoli, zoom, posizione di lettura e geometria. Se manca il monitor precedente riportare la finestra su quello disponibile.
- [ ] Dopo il riavvio di Linux tmux perde i processi. Conservare un elenco delle sole sessioni aperte all’ultimo salvataggio valido. Distinguere chiusura volontaria, arresto del sistema e socket temporaneamente indisponibile. Evitare che la prima lettura vuota cancelli l’elenco. Non richiamare indiscriminatamente `ripristina_tutte`.
- [ ] Ricreare le shell nella cartella salvata. Riprendere Claude con l’ID verificato della conversazione dove disponibile. Segnalare le sessioni irrecuperabili con possibilità di riprovare. Mai rieseguire l’ultimo comando. Documentare avvio al login, disattivazione e limiti per processi in corso o dati non salvati.

**Prova di uscita** — Riaprire due volte con tmux vivo, poi simulare perdita del solo server di prova. Verificare sessione chiusa intenzionalmente, cartella mancante e ripristino parziale. Infine provare un riavvio reale in VM. Registrare separatamente i tre risultati.

## Consegna di ogni fase

- [ ] Test ripetibili inclusi nel repository, comandi di esecuzione, dipendenze e risultati.
- [ ] Prova nella finestra Linux con mouse e tastiera, oltre ai test automatici. Indicare il tipo di input usato e cosa resta da verificare.
- [ ] README e traduzioni aggiornati per le funzioni cambiate. Revisione del diff pubblico per escludere dati personali.
- [ ] Segnare come completate solo le voci dimostrate. Riportare regressioni e passi per riprodurle.

# Come contribuire

Organizer è un progetto piccolo e personale: ogni aiuto è benvenuto.

## Cosa serve più di tutto

- **Traduzioni**: l'app è in 11 lingue (it, en, es, fr, de, pt, zh, ja, ru, hi, ar). Le traduzioni sono state scritte senza un madrelingua: correzioni e nuove lingue sono preziose.
- **Prove su altri PC**: monitor diversi, risoluzioni, Wayland (non testato), GNOME/KDE/altri desktop.
- **Trascinamento**: il riordino dei riquadri nel muro Qt è il punto che richiede più lavoro (animazioni e feedback visivo).

## Come aggiungere o correggere una lingua

1. Copia `app/i18n/en.json` in `app/i18n/<codice>.json` (codice ISO a due lettere, es. `nl`).
2. Cambia `_nome` con il nome della lingua nella lingua stessa (es. `"Nederlands"`).
3. Traduci i valori, lasciando invariati i segnaposto `{n}` e le chiavi.
4. Apri il muro Qt e premi il pulsante della lingua finché non compare la tua: la scelta viene ricordata.

Se una chiave manca, l'app usa l'inglese.

## Segnalazioni

Apri una issue indicando: sistema operativo, versione di Python e PySide6, cosa hai fatto e cosa è successo. Se possibile, allega una foto dello schermo.

## Sicurezza

Il riassunto e il `/clear` vengono digitati nei terminali delle sessioni Claude. Non segnalare pubblicamente un problema che potrebbe inviare comandi a sessioni sbagliate: apri una issue marcata come sensibile o scrivi al proprietario del repo.

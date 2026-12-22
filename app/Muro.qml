import QtQuick
import QtQuick.Window

Window {
    id: finestra
    width: 1440
    height: 900
    visible: true
    title: radice.t("app_title") + "  ·  v" + muro.versione
    color: "#0a0b0d"

    // ---- stato alla chiusura: posizione, dimensione, scheda e zoom tornano uguali alla riapertura ----
    readonly property var salvato: muro.statoIniziale
    property string ultimoStato: ""
    function ripristina() {
        var v = salvato
        if (!v || v.w === undefined) return
        var sw = Screen.desktopAvailableWidth, sh = Screen.desktopAvailableHeight
        var w = Math.max(640, Math.min(v.w, sw)), h = Math.max(480, Math.min(v.h, sh))
        width = w
        height = h
        if (v.x !== undefined && v.y !== undefined && v.x >= 0 && v.y >= 0 && v.x + w <= sw && v.y + h <= sh) {
            x = v.x
            y = v.y
        }
    }
    function statoCorrente() {
        return JSON.stringify({ x: x, y: y, w: width, h: height, scheda: muro.scheda, ingrandito: radice.ingrandito })
    }
    function guarda() {
        var t = statoCorrente()
        if (t !== ultimoStato) { ultimoStato = t; muro.salvaStato(t) }
    }
    // ogni secondo: scrive solo se è cambiato qualcosa (posizione, scheda, zoom)
    Timer { interval: 1000; repeat: true; running: true; onTriggered: finestra.guarda() }
    // zoom: ripristinato quando le sessioni sono caricate
    Timer {
        interval: 1500
        running: true
        onTriggered: {
            var z = finestra.salvato ? finestra.salvato.ingrandito : ""
            if (z && muro.dati[z]) radice.ingrandito = z
        }
    }
    onClosing: guarda()
    Component.onCompleted: ripristina()

    Rectangle {
        id: radice
        anchors.fill: parent
        color: "#0a0b0d"

        // ---- testi (dalle traduzioni in i18n/) ----
        function t(k) { var s = muro.stringhe; return (s && s[k]) ? s[k] : k }
        // plurali: la forma è scelta da Python, nella lingua corrente
        function tn(k, n) { return muro.testoPlurale(k, n) }
        function tnTesto(k, s) { return t(k).replace("{n}", s) }

        // ---- stato del trascinamento e della selezione ----
        property string trascinato: ""   // nome della sessione in trascinamento ("" = nessuno)
        property int posto: -1           // slot di destinazione (0..n-1)
        property real trasciX: 0
        property real trasciY: 0
        property real offX: 0
        property real offY: 0
        property var selezione: ({})     // nome -> true
        property string ingrandito: ""   // riquadro a tutta finestra ("" = muro)
        // ---- pannello terminale dentro il muro: attivo solo sul riquadro ingrandito ----
        property string pannelloNome: ""
        property bool pannelloAttivo: false
        property var righeVive: []
        property int richiestaFocus: 0
        TextMetrics { id: metriche; font.family: "monospace"; font.pixelSize: 12; text: "M" }
        function dimensioniPannello(w, h) {
            return [Math.max(20, Math.floor(w / metriche.advanceWidth)),
                    Math.max(5, Math.floor(h / metriche.height))]
        }
        // ---- selezione del testo nel terminale: celle [riga, colonna], colonna finale esclusa ----
        property Item pannelloVivo: null
        property var selInizio: null
        property var selFine: null
        property string selTesto: ""
        // le due estremità in ordine di lettura; null = nessuna selezione
        readonly property var sel: {
            var a = selInizio, b = selFine
            if (!a || !b || (a[0] === b[0] && a[1] === b[1])) return null
            return (a[0] < b[0] || (a[0] === b[0] && a[1] < b[1])) ? [a[0], a[1], b[0], b[1]] : [b[0], b[1], a[0], a[1]]
        }
        function testoSel() { return sel ? muro.testoPannello(pannelloNome, sel[0], sel[1], sel[2], sel[3]) : "" }
        function togliSel() { selInizio = null; selFine = null; selTesto = "" }
        function fineSel() { selTesto = testoSel(); muro.copia(selTesto, true) }
        // cella sotto un punto della griglia; meta: il confine fra due celle più vicino, per trascinare
        function cella(x, y, meta) {
            var p = pannelloVivo.mapFromItem(griglia, x, y), d = dimensioniPannello(pannelloVivo.width, pannelloVivo.height)
            return [Math.max(0, Math.min(d[1] - 1, Math.floor(p.y / metriche.height))),
                    Math.max(0, Math.min(d[0], Math.floor(p.x / metriche.advanceWidth + (meta ? 0.5 : 0))))]
        }
        // chi riceve i tasti: il terminale se è aperto, altrimenti il campo in basso
        function daiFocus() {
            if (azione !== "" || dialogoNuova) return
            if (pannelloAttivo) richiestaFocus++
            else if (destinatario() !== "") testoCampo.forceActiveFocus()
            else radice.forceActiveFocus()
        }
        onDialogoNuovaChanged: if (!dialogoNuova) daiFocus()
        Connections {
            target: muro
            function onNomiCambiati() {
                // la sessione ingrandita non è più qui (chiusa, o altra scheda): si torna al muro
                if (radice.ingrandito !== "" && muro.nomi.indexOf(radice.ingrandito) < 0) radice.ingrandito = ""
                // una sola sessione: è subito un terminale a tutta finestra
                if (muro.nomi.length === 1 && radice.ingrandito === "" && radice.trascinato === "") radice.ingrandito = muro.nomi[0]
            }
        }
        function cambiaPannello() {
            if (pannelloNome !== "" && pannelloNome !== ingrandito) {
                muro.chiudiPannello()
                pannelloNome = ""; pannelloAttivo = false; righeVive = []
            }
            if (ingrandito !== "" && !pannelloAttivo) {
                var d = dimensioniPannello(scorr.width - 16, scorr.height - 70)
                pannelloAttivo = muro.apriPannello(ingrandito, d[0], d[1])
                pannelloNome = pannelloAttivo ? ingrandito : ""
                if (pannelloAttivo) richiestaFocus++
            }
        }
        onIngranditoChanged: { togliSel(); cambiaPannello() }
        Timer {
            interval: 60
            repeat: true
            running: radice.pannelloAttivo
            onTriggered: {
                radice.righeVive = muro.righePannello(radice.pannelloNome)
                // il testo sotto l'evidenziazione è cambiato: si toglie quella, ma il testo scelto resta copiabile
                if (radice.sel && !presa.selezionando && radice.testoSel() !== radice.selTesto) { radice.selInizio = null; radice.selFine = null }
            }
        }
        // traduce un tasto in ciò che un terminale riceve; "" = tasto non per il terminale (F11, ecc.)
        function sequenza(ev) {
            var k = ev.key, m = ev.modifiers
            // Maiusc, Alt e Ctrl sulle frecce, come in xterm: ESC [ 1 ; modificatore lettera
            var mod = 1 + ((m & Qt.ShiftModifier) ? 1 : 0) + ((m & Qt.AltModifier) ? 2 : 0) + ((m & Qt.ControlModifier) ? 4 : 0)
            if (mod > 1) {
                var lettere = {}
                lettere[Qt.Key_Up] = "A"; lettere[Qt.Key_Down] = "B"; lettere[Qt.Key_Right] = "C"
                lettere[Qt.Key_Left] = "D"; lettere[Qt.Key_Home] = "H"; lettere[Qt.Key_End] = "F"
                if (lettere[k]) return "\x1b[1;" + mod + lettere[k]
            }
            // Maiusc+Invio e Alt+Invio: a capo senza inviare
            if (k === Qt.Key_Return || k === Qt.Key_Enter) return (m & (Qt.ShiftModifier | Qt.AltModifier)) ? "\x1b\r" : "\r"
            if (k === Qt.Key_Backspace) return "\x7f"
            if (k === Qt.Key_Tab) return "\t"
            if (k === Qt.Key_Backtab) return "\x1b[Z"
            if (k === Qt.Key_Escape) return "\x1b"
            if (k === Qt.Key_Left) return "\x1b[D"
            if (k === Qt.Key_Right) return "\x1b[C"
            if (k === Qt.Key_Up) return "\x1b[A"
            if (k === Qt.Key_Down) return "\x1b[B"
            if (k === Qt.Key_Home) return "\x1b[H"
            if (k === Qt.Key_End) return "\x1b[F"
            if (k === Qt.Key_Delete) return "\x1b[3~"
            if (k === Qt.Key_PageUp) return "\x1b[5~"
            if (k === Qt.Key_PageDown) return "\x1b[6~"
            if ((m & Qt.ControlModifier) && !(m & Qt.AltModifier) && k >= Qt.Key_A && k <= Qt.Key_Z)
                return String.fromCharCode(k - Qt.Key_A + 1)
            if (!(m & (Qt.ControlModifier | Qt.AltModifier)) && ev.text && ev.text.charCodeAt(0) >= 32)
                return ev.text
            if ((m & Qt.AltModifier) && !(m & Qt.ControlModifier) && ev.text && ev.text.charCodeAt(0) >= 32)
                return "\x1b" + ev.text
            return ""
        }
        focus: true
        Keys.onEscapePressed: {
            if (trascinato !== "") { presa.nomePremuto = ""; annullaTrascinamento() }
            else if (menuAperto) menuAperto = false
            else ingrandito = ""
        }
        Keys.onPressed: (event) => {
            if (event.key === Qt.Key_F11) {
                finestra.visibility = finestra.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen
                event.accepted = true
            }
        }
        Component.onCompleted: forceActiveFocus()

        readonly property int nTotale: muro.nomi.length
        readonly property int spazio: 8
        // sotto questa larghezza le azioni vanno nel menu «Altre azioni»
        readonly property bool stretto: radice.width < 1200
        property string sotto: ""        // riquadro sotto il puntatore, per la durata precisa
        property bool menuAperto: false
        // un solo calcolo dei riquadri (Python): disegno, destinazione del trascinamento, X e avvisi usano questi
        readonly property var geo: muro.geometria(nTotale, scorr.width, scorr.height)
        function rett(k) {
            var r = geo.riquadri
            return (k >= 0 && k < r.length) ? r[k] : { x: 0, y: 0, w: 1, h: 1 }
        }
        // posto sotto il puntatore: il riquadro il cui centro è più vicino a (x, y), tra i primi n+1
        function postoSotto(x, y, n) {
            var migliore = 0, dmin = Infinity
            for (var k = 0; k <= n && k < geo.riquadri.length; k++) {
                var r = geo.riquadri[k]
                var d = Math.pow(x - (r.x + r.w / 2), 2) + Math.pow(y - (r.y + r.h / 2), 2)
                if (d < dmin) { dmin = d; migliore = k }
            }
            return migliore
        }
        function annullaTrascinamento() { trascinato = ""; posto = -1 }

        // ordine visivo: i nomi senza il trascinato, con il segnaposto nel punto di destinazione
        readonly property var visuale: {
            var b = muro.nomi.filter(function (n) { return n !== radice.trascinato })
            if (radice.trascinato === "") return b
            var i = Math.max(0, Math.min(radice.posto, b.length))
            return b.slice(0, i).concat(["__segnaposto__"], b.slice(i))
        }

        // ---- attesa: livello 1..3 dopo 5, 10, 20 minuti; 4 = sessione morta ----
        // livello 0..4 calcolato in Python (livello_sessione): una sola regola per badge e riquadri
        function livello(d) { return (d && d.livello) ? d.livello : 0 }
        // colore, periodo di un'oscillazione (ms) e opacità minima per livello: più tempo passa, più veloce e più accesa
        readonly property var livelli: ({
            1: { colore: "#ffd66b", periodo: 2400, minOp: 0.75 },
            2: { colore: "#ff9f40", periodo: 1600, minOp: 0.7 },
            3: { colore: "#ff4d4d", periodo: 1100, minOp: 0.6 },
            4: { colore: "#ff4d4d", periodo: 900, minOp: 0.6 }
        })
        function coloreTesta(d) {
            var l = livello(d)
            if (l === 1) return "#6b4f12"
            if (l === 2) return "#7a4312"
            if (l === 3) return "#7a1f1f"
            if (l === 4) return "#6e1f1f"
            if (d && d.stato === "finita") return "#3a3f4a"
            return "#1d3b52"
        }
        function statoEtichetta(d) {
            if (!d) return ""
            if (d.stato === "morta") return t("state_dead")
            if (d.stato === "sconosciuto") return t("state_unknown")
            if (d.stato === "finita") return t("state_done")
            if (d.stato === "attesa") return d.attesa_testo ? tnTesto("wait_for", d.attesa_testo) : t("state_wait")
            return t("state_work")
        }

        // il clic sull'avviso lo riconosce: si trova dalle coordinate della griglia
        function inAllerta(k, x, y) {
            var nome = visuale[k]
            if (!nome || nome === "__segnaposto__") return false
            if (livello(muro.dati[nome]) === 0) return false
            var r = rett(k)
            var w = Math.min(230, r.w - 16), h = 84
            var ax = r.x + (r.w - w) / 2, ay = r.y + (r.h - h) / 2
            return x >= ax && x <= ax + w && y >= ay && y <= ay + h
        }

        function alterna(n) {
            var s = {}
            for (var k in selezione) s[k] = selezione[k]
            if (s[n]) delete s[n]; else s[n] = true
            selezione = s
        }
        // solo le sessioni visibili nel gruppo corrente: quelle di altri gruppi non sono bersagli
        function visibile(n) { return muro.nomi.indexOf(n) >= 0 && !!muro.dati[n] }
        function selezionati() {
            var r = []
            for (var k in selezione) if (selezione[k] && visibile(k)) r.push(k)
            return r
        }
        // ---- destinatario, azioni e conferma ----
        // scrivere e apri-nel-terminale vanno a un solo riquadro: quello ingrandito, o l'unico selezionato
        // destinatario della scrittura: la sessione ingrandita, altrimenti quella cliccata per ultima
        property string bersaglio: ""
        // storico dei comandi inviati dal campo: Su/Giù li richiamano come in un terminale
        property var storico: muro.storico
        // quante righe, dal fondo, sono scorse via dalla vista di ogni sessione (0 = in fondo)
        property var scorrimento: ({})
        function scorri(nome, righe) {
            var n = muro.dati[nome] && muro.dati[nome].anteprima ? muro.dati[nome].anteprima.length : 0
            var o = {}
            for (var k in scorrimento) o[k] = scorrimento[k]
            o[nome] = Math.max(0, Math.min(n - 1, (scorrimento[nome] || 0) + righe))
            scorrimento = o
        }
        function fondo(nome) {
            if (!scorrimento[nome]) return
            var o = {}
            for (var k in scorrimento) o[k] = scorrimento[k]
            delete o[nome]
            scorrimento = o
        }
        property int posStorico: -1
        function ricorda(testo) {
            if (testo === "") return
            muro.salvaComando(testo)
            var s = storico.slice()
            if (s.length === 0 || s[s.length - 1] !== testo) s.push(testo)
            storico = s.slice(-200)
            posStorico = -1
        }
        function destinatario() {
            if (ingrandito !== "" && visibile(ingrandito)) return ingrandito
            if (bersaglio !== "" && visibile(bersaglio)) return bersaglio
            return ""
        }
        // fotografia di conversazione e pannello delle sessioni mostrate nel dialogo di conferma
        function verifiche(nomi) {
            var v = {}
            for (var i = 0; i < nomi.length; i++) {
                var d = muro.dati[nomi[i]]
                if (d) v[nomi[i]] = { sid: d.sessione || "", pannello: d.pannello || "" }
            }
            return JSON.stringify(v)
        }
        // chiudere e riassumere: prima la selezione, senza selezione la sessione destinataria
        function chiudibili() {
            var s = selezionati()
            if (s.length > 0) return s
            return destinatario() !== "" ? [destinatario()] : []
        }
        // riassunto e chiusura passano sempre da una finestra di conferma
        property string azione: ""      // "riassumi" | "chiudi" | ""
        property var nomiAzione: []
        property string verificheAzione: ""   // conversazione e pannello mostrati nel dialogo
        function chiedi(a) {
            var nomi = a === "riassumi" ? (selezionati().length ? selezionati() : (destinatario() ? [destinatario()] : [])) : chiudibili()
            if (nomi.length === 0) return
            azione = a
            nomiAzione = nomi
            verificheAzione = verifiche(nomi)
        }
        // X sulla scheda: chiude solo quella, con la stessa conferma
        function chiediChiudi(nome) {
            var v = {}; v[nome] = true
            selezione = v
            bersaglio = nome
            chiedi("chiudi")
        }
        // X sulla scheda di gruppo: chiede conferma, poi toglie il gruppo (le sessioni restano)
        function chiediGruppo(nome) {
            azione = "gruppo"
            nomiAzione = [nome]
        }
        // «Annulla» è la scelta predefinita: Invio e Esc annullano, mai inviano
        function annulla() { azione = ""; nomiAzione = []; verificheAzione = ""; daiFocus() }
        function conferma() {
            var nomi = nomiAzione.slice()
            var a = azione
            var v = verificheAzione
            annulla()
            if (a === "riassumi") muro.riassumiEReset(nomi.join(","), v)
            if (a === "chiudi") {
                if (nomi.indexOf(ingrandito) >= 0) ingrandito = ""
                muro.chiudi(nomi.join(","), v)
            }
            if (a === "gruppo") muro.eliminaScheda(nomi[0])
            selezione = ({})
            daiFocus()
        }

        readonly property int idxLingua: {
            for (var i = 0; i < muro.lingue.length; i++) if (muro.lingue[i].code === muro.lingua) return i
            return 0
        }

        // ---- bottone semplice ----
        component Bottone: Rectangle {
            property string testo: ""
            property bool attivo: true
            signal premuto()
            height: 40
            radius: 8
            width: etichetta.implicitWidth + 28
            color: "transparent"
            border.color: attivo ? "#3a4150" : "#22262e"
            Text {
                id: etichetta
                anchors.centerIn: parent
                text: parent.testo
                color: parent.attivo ? "#e6e8ec" : "#5b6270"
                font.pixelSize: 13
            }
            MouseArea {
                anchors.fill: parent
                enabled: parent.attivo
                onClicked: parent.premuto()
            }
        }

        // ---- barra in alto: schede a sinistra, comandi a destra ----
        // schede: scorrono orizzontalmente quando non entrano nella barra
        Flickable {
            id: barraScorr
            x: 12
            y: 12
            width: Math.max(0, radice.width - 24 - (radice.stretto ? comandiStretti.width : comandi.width) - 16)
            height: 40
            contentWidth: barra.width
            contentHeight: 40
            clip: true
            flickableDirection: Flickable.HorizontalFlick
            boundsBehavior: Flickable.StopAtBounds
        Row {
            id: barra
            spacing: 8
            Repeater {
                model: muro.schede
                delegate: Item {
                    id: scheda
                    required property string modelData
                    readonly property bool attiva: muro.scheda === modelData
                    readonly property var al: muro.allerte[modelData] || ({ n: 0, liv: 0 })
                    readonly property var stileAllerta: al.liv > 0 ? radice.livelli[al.liv] : ({ colore: "#ffd66b", periodo: 1000, minOp: 1.0 })
                    width: testoScheda.implicitWidth + contaScheda.implicitWidth + 36 + (al.n > 0 ? badge.width + 12 : 0) + (modelData !== "Tutte" ? 26 : 0)
                    height: 40

                    // corpo della scheda: sfondo, linguetta alta sull'attiva
                    Rectangle {
                        anchors.fill: parent
                        radius: 8
                        color: scheda.attiva ? "#1d2027" : (ma.containsMouse ? "#161922" : "transparent")
                        // linea d'accento in basso sulla scheda attiva
                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 3
                            color: scheda.attiva ? "#5aa9ff" : "transparent"
                        }
                    }
                    Text {
                        id: testoScheda
                        anchors.left: parent.left
                        anchors.leftMargin: 12
                        anchors.verticalCenter: parent.verticalCenter
                        text: scheda.modelData === "Tutte" ? radice.t("tab_all") : scheda.modelData
                        color: scheda.attiva ? "#ffffff" : "#aab2bf"
                        font.pixelSize: 14
                        font.bold: scheda.attiva
                    }
                    // quante sessioni contiene la scheda
                    Text {
                        id: contaScheda
                        anchors.left: testoScheda.right
                        anchors.leftMargin: 6
                        anchors.verticalCenter: parent.verticalCenter
                        text: scheda.al.tot || 0
                        color: "#6f7786"
                        font.pixelSize: 12
                    }
                    // badge con il numero di sessioni in attenzione: lampeggia e cambia colore con il livello
                    Row {
                        id: badge
                        visible: scheda.al.n > 0
                        anchors.right: parent.right
                        anchors.rightMargin: scheda.modelData !== "Tutte" ? 26 : 10
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 5
                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 7
                            height: 7
                            radius: 4
                            color: scheda.stileAllerta.colore
                        }
                        Text {
                            id: testoBadge
                            text: scheda.al.n
                            color: scheda.stileAllerta.colore
                            font.pixelSize: 13
                            font.bold: true
                        }
                        SequentialAnimation on opacity {
                            running: badge.visible
                            loops: Animation.Infinite
                            NumberAnimation { from: scheda.stileAllerta.minOp; to: 1.0; duration: scheda.stileAllerta.periodo / 2; easing.type: Easing.InOutSine }
                            NumberAnimation { from: 1.0; to: scheda.stileAllerta.minOp; duration: scheda.stileAllerta.periodo / 2; easing.type: Easing.InOutSine }
                        }
                    }
                    MouseArea {
                        id: ma
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: { radice.ingrandito = ""; radice.selezione = ({}); radice.bersaglio = ""; radice.annullaTrascinamento(); muro.scegli(scheda.modelData) }
                    }
                    // separatore prima della X: la X è un bersaglio a parte, non la presa della scheda
                    Rectangle {
                        visible: scheda.modelData !== "Tutte"
                        x: scheda.width - 25
                        y: 9
                        width: 1
                        height: 22
                        color: "#2c313b"
                    }
                    // X: solo sui gruppi, non su «Tutte»
                    Text {
                        id: xGruppo
                        visible: scheda.modelData !== "Tutte"
                        anchors.right: parent.right
                        anchors.rightMargin: 9
                        anchors.verticalCenter: parent.verticalCenter
                        text: "✕"
                        color: xMa.containsMouse ? "#ffffff" : "#8b93a1"
                        font.pixelSize: 13
                        font.bold: true
                        MouseArea {
                            id: xMa
                            anchors.fill: parent
                            anchors.margins: -8
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: { radice.chiediGruppo(scheda.modelData) }
                        }
                    }
                }
            }
        }
        }
        // filo sotto le schede: la scheda attiva si stacca da questa linea
        Rectangle {
            x: 12
            y: 54
            width: radice.width - 24
            height: 1
            color: "#2c313b"
        }

        // azioni secondarie: una riga quando c'è spazio, altrimenti nel menu «Altre azioni»
        readonly property var azioniElenco: ["nuova", "tutte", "nessuna", "riassumi", "chiudi", "terminale", "lingua"]
        function testoAzione(id) {
            if (id === "nuova") return t("new_session")
            if (id === "tutte") return t("select_all")
            if (id === "nessuna") return t("clear_selection")
            if (id === "riassumi") return tn("summarize", selezionati().length)
            if (id === "chiudi") return tn("close_n", chiudibili().length)
            if (id === "terminale") return t("open_terminal")
            if (id === "lingua") return t("language_label") + ": " + (muro.lingue.length ? muro.lingue[idxLingua].nome : "")
            return ""
        }
        function attivaAzione(id) {
            if (id === "nuova") return true
            if (id === "nessuna" || id === "riassumi") return selezionati().length > 0
            if (id === "chiudi") return chiudibili().length > 0
            if (id === "terminale") return destinatario() !== ""
            return true
        }
        function eseguiAzione(id) {
            if (id === "nuova") { menuAperto = false; apriNuova(); return }
            if (id === "tutte") {
                var s = {}
                for (var i = 0; i < muro.nomi.length; i++) s[muro.nomi[i]] = true
                selezione = s
            } else if (id === "nessuna") selezione = ({})
            else if (id === "riassumi") chiedi("riassumi")
            else if (id === "chiudi") chiedi("chiudi")
            else if (id === "terminale") muro.apriTerminale(destinatario())
            else if (id === "lingua") muro.cambiaLingua(muro.lingue[(idxLingua + 1) % muro.lingue.length].code)
            menuAperto = false
        }

        // ---- nuova sessione (come «+ Sessione» della versione GTK): nome e cartella dentro ~/dev ----
        property bool dialogoNuova: false
        property string daMostrare: ""      // sessione appena creata: si mostra ingrandita quando compare nei dati
        property string erroreNuova: ""
        function apriNuova() {
            erroreNuova = ""
            dialogoNuova = true
            nomeNuova.text = ""
            cartellaNuova.text = muro.cartellaProposta(destinatario())
            nomeNuova.forceActiveFocus()
        }
        function creaNuova() {
            var n = muro.nomeSessione(nomeNuova.text), c = cartellaNuova.text.trim()
            var e = muro.nuovaSessione(n, c)
            if (e !== "") { erroreNuova = e; return }
            daMostrare = n
            dialogoNuova = false
        }
        Connections {
            target: muro
            function onDatiCambiati() {
                if (radice.daMostrare !== "" && muro.dati[radice.daMostrare]) {
                    radice.ingrandito = radice.daMostrare
                    radice.daMostrare = ""
                }
            }
        }
        Rectangle {
            id: dialogoNuovaBox
            visible: radice.dialogoNuova
            z: 100
            anchors.fill: parent
            color: "#b00a0b0d"
            MouseArea { anchors.fill: parent; onClicked: radice.dialogoNuova = false }
            Rectangle {
                anchors.centerIn: parent
                width: 460
                height: colonnaNuova.height + 32
                radius: 12
                color: "#171a21"
                border.color: "#2c313b"
                MouseArea { anchors.fill: parent }
                Column {
                    id: colonnaNuova
                    x: 16; y: 16
                    width: parent.width - 32
                    spacing: 8
                    Text { text: radice.t("new_session_name"); color: "#c9d1dc"; font.pixelSize: 13 }
                    Rectangle {
                        width: parent.width
                        height: 34
                        radius: 6
                        color: "#0f1116"
                        border.color: nomeNuova.activeFocus ? "#8cc4ff" : "#2c313b"
                        TextInput {
                            id: nomeNuova
                            anchors.fill: parent
                            anchors.margins: 9
                            color: "#ffffff"
                            font.pixelSize: 14
                            clip: true
                            Text { visible: !parent.text && !parent.activeFocus; text: "es. preventivo-rossi"; color: "#5d6573"; font.pixelSize: 14 }
                            Keys.onReturnPressed: radice.creaNuova()
                            Keys.onEnterPressed: radice.creaNuova()
                            Keys.onEscapePressed: radice.dialogoNuova = false
                        }
                    }
                    Text { text: radice.t("new_session_folder"); color: "#c9d1dc"; font.pixelSize: 13 }
                    Rectangle {
                        width: parent.width
                        height: 34
                        radius: 6
                        color: "#0f1116"
                        border.color: cartellaNuova.activeFocus ? "#8cc4ff" : "#2c313b"
                        TextInput {
                            id: cartellaNuova
                            objectName: "cartellaNuova"
                            anchors.fill: parent
                            anchors.margins: 9
                            color: "#ffffff"
                            font.pixelSize: 14
                            clip: true
                            Text { visible: !parent.text && !parent.activeFocus; text: "es. ADER (vuoto = ~/dev)"; color: "#5d6573"; font.pixelSize: 14 }
                            Keys.onReturnPressed: radice.creaNuova()
                            Keys.onEnterPressed: radice.creaNuova()
                            Keys.onEscapePressed: radice.dialogoNuova = false
                        }
                    }
                    Text {
                        text: radice.t("new_session_folder_hint")
                        color: "#8b93a1"
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                        width: parent.width
                    }
                    Text {
                        visible: radice.erroreNuova !== ""
                        text: radice.erroreNuova
                        color: "#ff8a8a"
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                        width: parent.width
                    }
                    Row {
                        anchors.right: parent.right
                        spacing: 8
                        Bottone { testo: radice.t("cancel"); onPremuto: radice.dialogoNuova = false }
                        Bottone { testo: radice.t("new_session_create"); onPremuto: radice.creaNuova() }
                    }
                }
            }
        }

        Row {
            id: comandi
            anchors.right: parent.right
            anchors.rightMargin: 12
            y: 14
            spacing: 8
            visible: !radice.stretto
            Bottone {
                visible: radice.ingrandito !== ""
                testo: radice.t("back_wall")
                onPremuto: radice.ingrandito = ""
            }
            Repeater {
                model: radice.azioniElenco
                delegate: Bottone {
                    required property string modelData
                    testo: radice.testoAzione(modelData)
                    attivo: radice.attivaAzione(modelData)
                    onPremuto: radice.eseguiAzione(modelData)
                }
            }
        }
        Row {
            id: comandiStretti
            anchors.right: parent.right
            anchors.rightMargin: 12
            y: 14
            spacing: 8
            visible: radice.stretto
            Bottone {
                visible: radice.ingrandito !== ""
                testo: radice.t("back_wall")
                onPremuto: radice.ingrandito = ""
            }
            Bottone {
                testo: radice.t("more_actions")
                onPremuto: radice.menuAperto = !radice.menuAperto
            }
        }
        // menu delle azioni quando la finestra è stretta: stesse azioni, una per riga
        Rectangle {
            id: menuAzioni
            visible: radice.stretto && radice.menuAperto
            z: 90
            x: radice.width - width - 12
            y: 56
            width: 260
            height: colonnaMenu.height + 16
            radius: 10
            color: "#171a21"
            border.width: 1
            border.color: "#3a4150"
            Column {
                id: colonnaMenu
                x: 8
                y: 8
                width: menuAzioni.width - 16
                spacing: 6
                Repeater {
                    model: radice.azioniElenco
                    delegate: Bottone {
                        required property string modelData
                        width: colonnaMenu.width
                        testo: radice.testoAzione(modelData)
                        attivo: radice.attivaAzione(modelData)
                        onPremuto: radice.eseguiAzione(modelData)
                    }
                }
            }
        }

        // ---- campo di scrittura: sempre visibile in basso; scrive al destinatario ----
        Rectangle {
            id: campo
            visible: !radice.pannelloAttivo     // con il terminale aperto si scrive lì
            z: 60
            x: 12
            y: radice.height - 72
            width: radice.width - 24 - 170
            height: 34
            radius: 6
            color: radice.destinatario() !== "" ? "#1d2027" : "#14161b"
            border.color: radice.destinatario() !== "" ? "#5aa9ff" : "#22262e"
            TextInput {
                id: testoCampo
                objectName: "campoScrivi"
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.right: parent.right
                anchors.leftMargin: 8
                anchors.rightMargin: 170
                color: "#e6e8ec"
                font.pixelSize: 14
                clip: true
                readOnly: radice.destinatario() === ""
                Keys.onUpPressed: {
                    if (radice.storico.length === 0) return
                    if (radice.posStorico < 0) radice.posStorico = radice.storico.length
                    radice.posStorico = Math.max(0, radice.posStorico - 1)
                    text = radice.storico[radice.posStorico]
                    cursorPosition = text.length
                }
                Keys.onDownPressed: {
                    if (radice.posStorico < 0) return
                    radice.posStorico = radice.posStorico + 1
                    if (radice.posStorico >= radice.storico.length) { radice.posStorico = -1; text = "" }
                    else text = radice.storico[radice.posStorico]
                    cursorPosition = text.length
                }
                Keys.onEscapePressed: {
                    if (radice.azione !== "") radice.annulla()
                    else radice.ingrandito = ""
                }
                onAccepted: {
                    var d = radice.destinatario()
                    if (text !== "" && d !== "") { radice.ricorda(text); radice.fondo(d); muro.scrivi(d, text) }
                    text = ""
                }
                Text {
                    anchors.fill: parent
                    verticalAlignment: Text.AlignVCenter
                    text: radice.destinatario() !== "" ? "" : radice.t("write_pick")
                    color: "#8a93a3"
                    font.pixelSize: 13
                    visible: testoCampo.text === "" && radice.destinatario() === ""
                }
                // il destinatario resta sempre leggibile a destra del testo
                Text {
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: radice.destinatario() !== "" ? radice.tnTesto("write_to_short", radice.destinatario()) : ""
                    color: "#5aa9ff"
                    font.pixelSize: 13
                    font.bold: true
                }
            }
        }
        Row {
            visible: !radice.pannelloAttivo
            z: 60
            x: radice.width - 12 - width
            y: radice.height - 70
            spacing: 6
            Bottone {
                testo: "Esc"
                attivo: radice.destinatario() !== ""
                onPremuto: { muro.tasto(radice.destinatario(), "Escape"); radice.daiFocus() }
            }
            Bottone {
                testo: "Ctrl-C"
                attivo: radice.destinatario() !== ""
                onPremuto: { muro.tasto(radice.destinatario(), "C-c"); radice.daiFocus() }
            }
        }

        // ---- finestra di conferma: riassunto e chiusura ----
        Rectangle {
            id: avvisoConferma
            anchors.fill: parent
            z: 100
            visible: radice.azione !== ""
            color: "#b0000000"
            focus: visible
            onVisibleChanged: if (visible) forceActiveFocus()
            Keys.onEscapePressed: radice.annulla()
            Keys.onReturnPressed: radice.annulla()
            Keys.onEnterPressed: radice.annulla()
            MouseArea { anchors.fill: parent }   // i clic non passano sotto
            Rectangle {
                anchors.centerIn: parent
                width: 560
                height: contenuto.height + 40
                radius: 12
                color: "#171a21"
                border.width: 2
                border.color: radice.azione === "chiudi" ? "#ff4d4d" : "#5aa9ff"
                Column {
                    id: contenuto
                    x: 20
                    y: 20
                    width: parent.width - 40
                    spacing: 12
                    Text {
                        width: parent.width
                        wrapMode: Text.Wrap
                        color: "#ffffff"
                        font.pixelSize: 18
                        font.bold: true
                        text: radice.azione === "chiudi"
                              ? radice.tn("confirm_close", radice.nomiAzione.length)
                              : (radice.azione === "gruppo"
                                 ? radice.tn("confirm_group", radice.nomiAzione[0])
                                 : radice.tn("confirm_summary", radice.nomiAzione.length))
                    }
                    Text {
                        width: parent.width
                        wrapMode: Text.Wrap
                        color: "#c9d1dc"
                        font.pixelSize: 14
                        text: radice.nomiAzione.join(", ")
                    }
                    Text {
                        width: parent.width
                        wrapMode: Text.Wrap
                        visible: radice.azione === "chiudi"
                        color: "#ff8a8a"
                        font.pixelSize: 13
                        text: radice.t("undo_warning")
                    }
                    Row {
                        anchors.right: parent.right
                        spacing: 10
                        Bottone {
                            testo: radice.t("cancel")
                            onPremuto: radice.annulla()
                        }
                        Bottone {
                            testo: radice.t("confirm")
                            onPremuto: radice.conferma()
                        }
                    }
                }
            }
        }

        // ---- riga in basso: contatore, suggerimento, ultimo avviso ----
        Text {
            id: piede
            anchors.left: parent.left
            anchors.leftMargin: 14
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 8
            font.pixelSize: 12
            text: radice.trascinato !== ""
                  ? "⠿ " + radice.trascinato + "  →  " + (radice.posto + 1) + " / " + muro.nomi.length + "  ·  " + radice.t("drop_here")
                  : radice.tn("count", muro.nomi.length) + "  ·  " + radice.t("hint") + (radice.geo.altezza > scorr.height ? "  ·  " + radice.t("scroll_hint") : "")
            color: radice.trascinato !== "" ? "#8cc4ff" : "#8a93a3"
            font.bold: radice.trascinato !== ""
        }
        Text {
            anchors.right: parent.right
            anchors.rightMargin: 14
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 8
            color: "#f2c14e"
            font.pixelSize: 12
            text: muro.avviso
        }

        // ---- griglia: scorre in verticale quando i riquadri non hanno altezza leggibile (Shift + rotella) ----
        Flickable {
            id: scorr
            x: 12
            y: 62
            width: radice.width - 24
            height: radice.height - 62 - (radice.pannelloAttivo ? 26 : 84)
            contentWidth: width
            contentHeight: griglia.height
            clip: true
            interactive: false
            boundsBehavior: Flickable.StopAtBounds
        Item {
            id: griglia
            width: scorr.width
            height: Math.max(scorr.height, radice.geo.altezza)

            // segnaposto: il posto di destinazione, grigio e numerato
            Rectangle {
                id: segnaposto
                visible: radice.trascinato !== ""
                readonly property var rq: radice.rett(Math.max(0, radice.posto))
                width: rq.w
                height: rq.h
                x: rq.x
                y: rq.y
                radius: 10
                color: "#1f232b"
                border.color: "#8a93a3"
                border.width: 2
                Text {
                    anchors.centerIn: parent
                    text: radice.posto + 1
                    color: "#4a5263"
                    font.pixelSize: 56
                    font.bold: true
                }
            }
            // etichetta della destinazione: sta sopra a tutto, così il riquadro trascinato non la copre
            Rectangle {
                visible: segnaposto.visible
                z: 40
                width: testoPosto.implicitWidth + 28
                height: 34
                radius: 17
                color: "#2a3040"
                border.color: "#8a93a3"
                border.width: 1
                x: segnaposto.x + (segnaposto.width - width) / 2
                y: segnaposto.y + segnaposto.height - height - 10
                Text {
                    id: testoPosto
                    anchors.centerIn: parent
                    text: "«" + radice.trascinato + "»  →  " + (radice.posto + 1) + " / " + muro.nomi.length + "  ·  " + radice.t("drop_here")
                    color: "#e6e8ec"
                    font.pixelSize: 15
                    font.bold: true
                }
            }
            // durata precisa al passaggio del mouse su un avviso
            Rectangle {
                id: suggerimentoDurata
                readonly property int idxS: radice.sotto !== "" ? radice.visuale.indexOf(radice.sotto) : -1
                readonly property var rq: radice.rett(Math.max(0, idxS))
                visible: radice.trascinato === "" && radice.ingrandito === "" && idxS >= 0 && radice.livello(muro.dati[radice.sotto]) > 0
                z: 45
                width: testoDurata.implicitWidth + 20
                height: 28
                radius: 6
                color: "#0a0b0d"
                border.color: "#3a4150"
                x: Math.max(0, Math.min(rq.x + 10, scorr.width - width - 4))
                y: rq.y + rq.h - 42
                Text {
                    id: testoDurata
                    anchors.centerIn: parent
                    color: "#e6e8ec"
                    font.pixelSize: 12
                    text: visible ? (muro.dati[radice.sotto].attesa_preciso || "") : ""
                }
            }

            // una presa unica sulla griglia: lavora in coordinate della griglia (ferme), non dei riquadri che si muovono
            MouseArea {
                id: presa
                anchors.fill: parent
                z: 50
                acceptedButtons: Qt.LeftButton
                hoverEnabled: true
                cursorShape: radice.trascinato !== "" ? Qt.ClosedHandCursor : (suX ? Qt.PointingHandCursor : (suTesta ? Qt.OpenHandCursor : (suTesto ? Qt.IBeamCursor : Qt.ArrowCursor)))
                property bool suTesto: false        // il puntatore è sul testo del terminale
                property bool suTesta: false        // il puntatore è su un'intestazione: da lì si trascina
                property bool suX: false            // il puntatore è sulla X di chiusura
                property string nomePremuto: ""     // riquadro da trascinare (solo dall'intestazione)
                property string nomeCliccato: ""    // riquadro toccato (per selezionarlo)
                property bool suAvviso: false
                property bool selezionando: false   // si sta trascinando sul testo del terminale
                property double ultimoDoppio: 0     // per il triplo clic
                function suTerminale(x, y) { return radice.pannelloAttivo && radice.pannelloVivo !== null && radice.ingrandito !== "" && y > 30 }
                property string nomeX: ""           // X di chiusura premuta su questo riquadro
                property real premX: 0
                property real premY: 0

                // la X sta nei 30 px in alto a destra dell'intestazione
                function dentroX(k, x, y) {
                    var r = radice.rett(k)
                    return x - r.x >= r.w - 30 && y - r.y <= 30
                }

                function suXIngrandito(x, y) { return radice.ingrandito !== "" && x >= scorr.width - 30 && y <= 30 }

                function riquadroSotto(x, y) {
                    if (radice.ingrandito !== "") return -1
                    for (var k = 0; k < radice.nTotale; k++) {
                        var r = radice.rett(k)
                        if (x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h) return k
                    }
                    return -1
                }

                onPressed: (mouse) => {
                    nomePremuto = ""; nomeCliccato = ""; suAvviso = false; nomeX = ""
                    if (suXIngrandito(mouse.x, mouse.y)) { nomeX = radice.ingrandito; return }
                    if (suTerminale(mouse.x, mouse.y)) {
                        radice.togliSel()
                        if (Date.now() - ultimoDoppio < 400) {      // triplo clic: tutta la riga
                            ultimoDoppio = 0
                            var rr = radice.cella(mouse.x, mouse.y, false)[0]
                            radice.selInizio = [rr, 0]
                            radice.selFine = [rr, radice.dimensioniPannello(radice.pannelloVivo.width, 0)[0]]
                            radice.fineSel()
                            return
                        }
                        selezionando = true
                        radice.selInizio = radice.cella(mouse.x, mouse.y, true)
                        radice.selFine = radice.selInizio
                        return
                    }
                    var k = riquadroSotto(mouse.x, mouse.y)
                    if (k < 0) return
                    var nome = radice.visuale[k]
                    if (nome === "__segnaposto__") return
                    if (dentroX(k, mouse.x, mouse.y)) { nomeX = nome; return }
                    premX = mouse.x; premY = mouse.y
                    nomeCliccato = nome
                    suAvviso = radice.inAllerta(k, mouse.x, mouse.y)
                    var r = radice.rett(k)
                    if (mouse.y - r.y <= 30 && !suAvviso) {
                        nomePremuto = nome
                        radice.offX = mouse.x - r.x
                        radice.offY = mouse.y - r.y
                    }
                }

                onPositionChanged: (mouse) => {
                    if (selezionando) { if (radice.pannelloVivo) radice.selFine = radice.cella(mouse.x, mouse.y, true); return }
                    if (!pressed) {
                        suTesto = suTerminale(mouse.x, mouse.y)
                        var h = riquadroSotto(mouse.x, mouse.y)
                        var x = suXIngrandito(mouse.x, mouse.y) || (h >= 0 && dentroX(h, mouse.x, mouse.y))
                        var t = h >= 0 && !x && mouse.y - radice.rett(h).y <= 30 && !radice.inAllerta(h, mouse.x, mouse.y)
                        if (x !== suX) suX = x
                        if (t !== suTesta) suTesta = t
                        radice.sotto = h >= 0 ? radice.visuale[h] : ""
                        return
                    }
                    if (nomePremuto === "") return
                    if (radice.trascinato === "") {
                        if (Math.hypot(mouse.x - premX, mouse.y - premY) < 6) return
                        radice.trascinato = nomePremuto
                    }
                    radice.trasciX = mouse.x - radice.offX
                    radice.trasciY = mouse.y - radice.offY
                    // il posto è quello sotto il puntatore, non sotto il centro del riquadro
                    var p = radice.postoSotto(mouse.x, mouse.y, radice.nTotale - 1)
                    if (p !== radice.posto) radice.posto = p
                }

                // doppio clic: ingrandisce il riquadro; un altro, sull'intestazione, torna al muro (sul testo del terminale no)
                onDoubleClicked: (mouse) => {
                    if (suTerminale(mouse.x, mouse.y)) {            // doppio clic sul testo: la parola
                        selezionando = false
                        ultimoDoppio = Date.now()
                        var cl = radice.cella(mouse.x, mouse.y, false)
                        var pa = muro.parolaPannello(radice.pannelloNome, cl[0], cl[1])
                        radice.selInizio = [cl[0], pa[0]]
                        radice.selFine = [cl[0], pa[1]]
                        radice.fineSel()
                        return
                    }
                    if (radice.ingrandito !== "") { if (mouse.y <= 30 || !radice.pannelloAttivo) radice.ingrandito = ""; return }
                    var k = riquadroSotto(mouse.x, mouse.y)
                    if (k < 0) return
                    var nome = radice.visuale[k]
                    if (nome === "__segnaposto__" || radice.inAllerta(k, mouse.x, mouse.y)) return
                    radice.annullaTrascinamento()
                    radice.bersaglio = nome
                    radice.ingrandito = nome
                }

                onCanceled: {
                    radice.annullaTrascinamento()
                    nomePremuto = ""; nomeCliccato = ""; selezionando = false
                }
                onExited: { suTesta = false; suTesto = false; suX = false; radice.sotto = "" }

                // rotella: scorre il testo del riquadro sotto il puntatore (su = più vecchie righe)
                onWheel: (wheel) => {
                    if ((wheel.modifiers & Qt.ShiftModifier) && radice.ingrandito === "") {
                        var massimo = Math.max(0, scorr.contentHeight - scorr.height)
                        scorr.contentY = Math.max(0, Math.min(massimo, scorr.contentY - wheel.angleDelta.y / 120 * 60))
                        wheel.accepted = true
                        return
                    }
                    var nome = radice.ingrandito !== "" ? radice.ingrandito : ""
                    if (nome === "") {
                        var k = riquadroSotto(wheel.x, wheel.y)
                        if (k < 0) return
                        nome = radice.visuale[k]
                        if (nome === "__segnaposto__") return
                    }
                    var passi = Math.round(wheel.angleDelta.y / 120) * 3
                    if (passi !== 0 && radice.pannelloAttivo) { radice.togliSel(); muro.scorriPannello(nome, passi) }
                    else if (passi !== 0) radice.scorri(nome, passi)
                    wheel.accepted = true
                }

                onReleased: (mouse) => {
                    if (selezionando) { selezionando = false; radice.fineSel(); radice.daiFocus(); return }
                    if (nomeX !== "") {
                        var kx = riquadroSotto(mouse.x, mouse.y)
                        if (suXIngrandito(mouse.x, mouse.y) || kx >= 0 && radice.visuale[kx] === nomeX && dentroX(kx, mouse.x, mouse.y)) radice.chiediChiudi(nomeX)
                        nomeX = ""
                        return
                    }
                    if (radice.trascinato !== "") {
                        if (radice.posto >= 0) muro.sposta(radice.trascinato, radice.posto)
                    } else if (nomeCliccato !== "") {
                        var k = riquadroSotto(mouse.x, mouse.y)
                        if (k >= 0 && suAvviso && radice.inAllerta(k, mouse.x, mouse.y)) {
                            // toglie l'avviso e rende anche questa sessione destinataria della scrittura
                            muro.riconosci(nomeCliccato)
                            var v = {}; v[nomeCliccato] = true; radice.selezione = v
                            radice.bersaglio = nomeCliccato
                        } else if (Math.hypot(mouse.x - premX, mouse.y - premY) < 6) {
                            // clic: questa sessione diventa destinataria e unica selezionata; Ctrl+clic aggiunge o toglie
                            if (mouse.modifiers & Qt.ControlModifier) {
                                // Ctrl+clic: solo selezione multipla, il destinatario della scrittura non cambia
                                radice.alterna(nomeCliccato)
                            } else {
                                var u = {}; u[nomeCliccato] = true; radice.selezione = u
                                radice.bersaglio = nomeCliccato
                            }
                        }
                    }
                    radice.annullaTrascinamento()
                    nomePremuto = ""
                    nomeCliccato = ""
                    radice.daiFocus()
                }
            }

            Repeater {
                model: muro.membri
                delegate: Item {
                    id: tile
                    required property string modelData
                    readonly property string nome: modelData
                    readonly property var d: muro.dati[nome] || ({})
                    readonly property int liv: radice.livello(d)
                    readonly property bool inTrascinamento: radice.trascinato === nome
                    readonly property bool selezionato: radice.selezione[nome] === true
                    readonly property int idx: radice.visuale.indexOf(nome)
                    readonly property string fase: muro.pendenti[nome] || ""
                    readonly property real periodo: liv > 0 ? radice.livelli[liv].periodo : 1000
                    readonly property real minOp: liv > 0 ? radice.livelli[liv].minOp : 1
                    readonly property string colAllerta: liv > 0 ? radice.livelli[liv].colore : "#ffd66b"

                    readonly property bool zoom: radice.ingrandito === nome
                    readonly property var rq: radice.rett(Math.max(0, idx))
                    width: zoom ? scorr.width : rq.w
                    height: zoom ? scorr.height : rq.h
                    x: inTrascinamento ? radice.trasciX : (zoom ? 0 : rq.x)
                    y: inTrascinamento ? radice.trasciY : (zoom ? 0 : rq.y)
                    onZoomChanged: if (zoom) scorr.contentY = 0
                    // sollevato: 1 mentre si trascina, torna a 0 dopo il rilascio (resta sopra finché atterra)
                    property real sollevato: inTrascinamento ? 1 : 0
                    Behavior on sollevato { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                    z: sollevato > 0 ? 20 : 1
                    visible: (idx >= 0 || inTrascinamento) && (radice.ingrandito === "" || radice.ingrandito === nome)
                    // si rimpicciolisce attorno al punto di presa: resta sotto il puntatore e lascia vedere la destinazione
                    transform: Scale {
                        origin.x: radice.offX
                        origin.y: radice.offY
                        xScale: 1 - 0.3 * tile.sollevato
                        yScale: 1 - 0.3 * tile.sollevato
                    }

                    Behavior on x {
                        enabled: !tile.inTrascinamento
                        NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
                    }
                    Behavior on y {
                        enabled: !tile.inTrascinamento
                        NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
                    }

                    // ombra del riquadro sollevato: due rettangoli, solo per quello trascinato
                    Rectangle {
                        visible: tile.sollevato > 0
                        x: -14; y: 6
                        width: parent.width + 28; height: parent.height + 30
                        radius: 24
                        color: "#000000"
                        opacity: 0.35 * tile.sollevato
                    }
                    Rectangle {
                        visible: tile.sollevato > 0
                        x: -6; y: 2
                        width: parent.width + 12; height: parent.height + 14
                        radius: 16
                        color: "#000000"
                        opacity: 0.5 * tile.sollevato
                    }

                    Rectangle {
                        id: corpo
                        anchors.fill: parent
                        radius: 10
                        color: tile.inTrascinamento ? "#141a24" : "#0f1116"
                        border.width: tile.inTrascinamento ? 4 : (tile.selezionato ? 3 : 1)
                        border.color: tile.inTrascinamento ? "#8cc4ff" : (tile.selezionato ? "#f2c14e" : "#2c313b")
                        opacity: tile.inTrascinamento ? 0.96 : (radice.trascinato !== "" ? 0.6 : 1.0)
                        Behavior on opacity { NumberAnimation { duration: 180 } }
                        clip: true

                        // intestazione: colore per stato, più acceso col passare dei minuti
                        Rectangle {
                            id: testa
                            width: parent.width
                            height: 30
                            color: tile.inTrascinamento ? "#2f6fb8" : radice.coloreTesta(tile.d)
                            Row {
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.left: parent.left
                                anchors.leftMargin: 10
                                spacing: 10
                                Text { text: "⠿"; color: "#c9d1dc"; font.pixelSize: 16 }
                                Text { text: tile.nome; color: "#ffffff"; font.pixelSize: 15; font.bold: true }
                                Text { text: radice.statoEtichetta(tile.d); color: "#c9d1dc"; font.pixelSize: 13 }
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.right: parent.right
                                anchors.rightMargin: 9
                                text: "✕"
                                color: "#c9d1dc"
                                font.pixelSize: 15
                                font.bold: true
                            }
                            Row {
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.right: parent.right
                                anchors.rightMargin: 34
                                spacing: 10
                                Text {
                                    visible: tile.fase !== ""
                                    text: tile.fase === "riassunto" ? radice.t("phase_summary") : radice.t("phase_reset")
                                    color: "#f2c14e"
                                    font.pixelSize: 13
                                    font.bold: true
                                }
                                Text {
                                    visible: tile.selezionato
                                    text: "✔"
                                    color: "#f2c14e"
                                    font.pixelSize: 15
                                    font.bold: true
                                }
                            }
                        }

                        // anteprima del terminale: le ultime righe dello schermo
                        Text {
                            visible: !pannello.attivo
                            anchors.top: testa.bottom
                            anchors.bottom: piedeRiquadro.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 8
                            clip: true
                            verticalAlignment: Text.AlignBottom
                            text: {
                                var r = tile.d.anteprima || []
                                var off = radice.scorrimento[tile.nome] || 0
                                return r.slice(0, Math.max(0, r.length - off)).join("\n")
                            }
                            color: "#c9d1dc"
                            font.family: "monospace"
                            font.pixelSize: 12
                            wrapMode: Text.NoWrap
                        }

                        // terminale vero (PTY + tmux): solo sul riquadro ingrandito
                        Item {
                            id: pannello
                            readonly property bool attivo: tile.zoom && radice.pannelloAttivo && radice.pannelloNome === tile.nome
                            anchors.top: testa.bottom
                            anchors.bottom: piedeRiquadro.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 8
                            visible: attivo
                            clip: true
                            focus: attivo
                            onAttivoChanged: if (attivo) { radice.pannelloVivo = pannello; radice.daiFocus(); misura.restart() }
                            // i riquadri si ricreano quando nasce o muore una sessione: il terminale riprende i tasti
                            Component.onCompleted: if (attivo) { radice.pannelloVivo = pannello; radice.daiFocus(); misura.restart() }
                            onWidthChanged: if (attivo) misura.restart()
                            onHeightChanged: if (attivo) misura.restart()
                            Timer {
                                id: misura
                                interval: 80
                                onTriggered: if (pannello.attivo) {
                                    var d = radice.dimensioniPannello(pannello.width, pannello.height)
                                    muro.ridimensionaPannello(tile.nome, d[0], d[1])
                                }
                            }
                            Connections {
                                target: radice
                                function onRichiestaFocusChanged() { if (pannello.attivo) pannello.forceActiveFocus() }
                            }
                            // evidenziazione della selezione, una striscia per riga
                            Repeater {
                                model: pannello.attivo && radice.sel ? radice.sel[2] - radice.sel[0] + 1 : 0
                                delegate: Rectangle {
                                    required property int index
                                    readonly property var s: radice.sel || [0, 0, 0, 0]
                                    readonly property int da: index === 0 ? s[1] : 0
                                    readonly property int a: index === s[2] - s[0] ? s[3] : Math.floor(pannello.width / metriche.advanceWidth)
                                    z: 1
                                    x: da * metriche.advanceWidth
                                    y: (s[0] + index) * metriche.height
                                    width: Math.max(0, a - da) * metriche.advanceWidth
                                    height: metriche.height
                                    color: "#5aa9ff"
                                    opacity: 0.4
                                }
                            }
                            Repeater {
                                model: pannello.attivo ? radice.righeVive.length : 0
                                delegate: Text {
                                    required property int index
                                    y: index * metriche.height
                                    text: radice.righeVive[index] || ""
                                    textFormat: Text.RichText
                                    color: "#c9d1dc"
                                    font.family: "monospace"
                                    font.pixelSize: 12
                                    wrapMode: Text.NoWrap
                                }
                            }
                            Keys.onPressed: (ev) => {
                                if ((ev.key === Qt.Key_V && (ev.modifiers & Qt.ControlModifier) && (ev.modifiers & Qt.ShiftModifier))
                                        || (ev.key === Qt.Key_Insert && (ev.modifiers & Qt.ShiftModifier))) {
                                    muro.incollaPannello(tile.nome)
                                    ev.accepted = true
                                    return
                                }
                                if (ev.key === Qt.Key_C && (ev.modifiers & Qt.ControlModifier) && (ev.modifiers & Qt.ShiftModifier)) {
                                    muro.copia(radice.selTesto, false)      // senza selezione non fa nulla: non interrompe Claude
                                    ev.accepted = true
                                    return
                                }
                                var s = radice.sequenza(ev)
                                if (s === "") { ev.accepted = false; return }
                                radice.togliSel()
                                muro.tastoPannello(tile.nome, s)
                                ev.accepted = true
                            }
                        }

                        // indicatore: quante righe sono scorse via dal fondo
                        Text {
                            anchors.top: testa.bottom
                            anchors.right: parent.right
                            anchors.margins: 8
                            visible: (radice.scorrimento[tile.nome] || 0) > 0
                            text: "↑ " + (radice.scorrimento[tile.nome] || 0)
                            color: "#5aa9ff"
                            font.pixelSize: 12
                            font.bold: true
                        }

                        // piede: modello, turni, contesto
                        Text {
                            id: piedeRiquadro
                            anchors.bottom: parent.bottom
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 6
                            elide: Text.ElideRight
                            color: "#8a93a3"
                            font.pixelSize: 11
                            text: [tile.d.modello,
                                   tile.d.turni !== undefined && tile.d.turni !== null ? tile.d.turni + " turni" : "",
                                   tile.d.contesto ? "contesto " + tile.d.contesto : ""]
                                  .filter(function (x) { return x }).join("  ·  ")
                        }

                        // avviso al centro: dopo 5 minuti di attesa, o sessione morta; clic = riconosciuto
                        Rectangle {
                            id: allerta
                            anchors.centerIn: parent
                            width: Math.min(230, tile.width - 16)
                            height: 84
                            radius: 14
                            color: "#0f1116"
                            border.width: 1.5
                            border.color: tile.colAllerta
                            visible: tile.liv > 0
                            Column {
                                anchors.centerIn: parent
                                spacing: 2
                                Text {
                                    id: iconaAllerta
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: tile.liv === 4 ? "✖" : "⚠"
                                    color: tile.colAllerta
                                    font.pixelSize: 28
                                    // il ritmo cresce con il livello; con la riduzione del movimento l'icona resta ferma
                                    SequentialAnimation on opacity {
                                        running: allerta.visible && !radice.riduciMovimento
                                        loops: Animation.Infinite
                                        NumberAnimation { from: tile.minOp; to: 1.0; duration: tile.periodo / 2; easing.type: Easing.InOutSine }
                                        NumberAnimation { from: 1.0; to: tile.minOp; duration: tile.periodo / 2; easing.type: Easing.InOutSine }
                                    }
                                }
                                Text {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: tile.liv === 4 ? radice.t("dead_alert") : radice.tnTesto("wait_for", tile.d.attesa_testo || "")
                                    color: tile.colAllerta
                                    font.pixelSize: 15
                                    font.bold: true
                                }
                            }
                        }
                    }
                }
            }
        }
        }
    }
}

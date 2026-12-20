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
        function tn(k, n) { return t(k).replace("{n}", n) }

        // ---- stato del trascinamento e della selezione ----
        property string trascinato: ""   // nome della sessione in trascinamento ("" = nessuno)
        property int posto: -1           // slot di destinazione (0..n-1)
        property real trasciX: 0
        property real trasciY: 0
        property real offX: 0
        property real offY: 0
        property var selezione: ({})     // nome -> true
        property string ingrandito: ""   // riquadro a tutta finestra ("" = muro)
        focus: true
        Keys.onEscapePressed: ingrandito = ""
        Component.onCompleted: forceActiveFocus()

        readonly property int nTotale: muro.nomi.length
        readonly property int colonne: Math.max(1, Math.ceil(Math.sqrt(nTotale)))
        readonly property int righe: Math.max(1, Math.ceil(nTotale / colonne))
        readonly property int spazio: 8
        readonly property real tileW: Math.max(1, (griglia.width - spazio * (colonne - 1)) / colonne)
        readonly property real tileH: Math.max(1, (griglia.height - spazio * (righe - 1)) / righe)

        function xSlot(k) { return (k % colonne) * (tileW + spazio) }
        function ySlot(k) { return Math.floor(k / colonne) * (tileH + spazio) }
        // posto sotto il puntatore: la cella della griglia che contiene (x, y), al massimo n
        function postoSotto(x, y, n) {
            var c = Math.max(0, Math.min(colonne - 1, Math.floor((x + spazio / 2) / (tileW + spazio))))
            var r = Math.max(0, Math.min(righe - 1, Math.floor((y + spazio / 2) / (tileH + spazio))))
            return Math.min(r * colonne + c, n)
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
        function livello(d) {
            if (!d || !d.stato) return 0
            if (d.stato === "morta") return 4
            if (d.stato === "attesa" && (d.attesa_min || 0) >= 5) {
                var m = d.attesa_min
                return m >= 20 ? 3 : (m >= 10 ? 2 : 1)
            }
            return 0
        }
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
            if (d.stato === "attesa") return (d.attesa_min || 0) > 0 ? tn("wait_min", d.attesa_min) : t("state_wait")
            return t("state_work")
        }

        // il clic sull'avviso lo riconosce: si trova dalle coordinate della griglia
        function inAllerta(k, x, y) {
            var nome = visuale[k]
            if (!nome || nome === "__segnaposto__") return false
            if (livello(muro.dati[nome]) === 0) return false
            var w = Math.min(230, tileW - 16), h = 84
            var ax = xSlot(k) + (tileW - w) / 2, ay = ySlot(k) + (tileH - h) / 2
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
        function annulla() { azione = ""; nomiAzione = []; verificheAzione = ""; if (destinatario() !== "") testoCampo.forceActiveFocus() }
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
            if (destinatario() !== "") testoCampo.forceActiveFocus()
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
            height: 36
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
        Row {
            id: barra
            x: 12
            y: 12
            spacing: 8
            Repeater {
                model: muro.schede
                delegate: Item {
                    id: scheda
                    required property string modelData
                    readonly property bool attiva: muro.scheda === modelData
                    readonly property var al: muro.allerte[modelData] || ({ n: 0, liv: 0 })
                    readonly property var stileAllerta: al.liv > 0 ? radice.livelli[al.liv] : ({ colore: "#ffd66b", periodo: 1000, minOp: 1.0 })
                    width: testoScheda.implicitWidth + 24 + (al.n > 0 ? badge.width + 12 : 0) + (modelData !== "Tutte" ? 22 : 0)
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
                        onClicked: { radice.ingrandito = ""; radice.selezione = ({}); radice.bersaglio = ""; muro.scegli(scheda.modelData) }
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
        // filo sotto le schede: la scheda attiva si stacca da questa linea
        Rectangle {
            x: 12
            y: 54
            width: radice.width - 24
            height: 1
            color: "#2c313b"
        }

        Row {
            id: comandi
            anchors.right: parent.right
            anchors.rightMargin: 12
            y: 14
            spacing: 8
            Bottone {
                visible: radice.ingrandito !== ""
                testo: radice.t("back_wall")
                onPremuto: radice.ingrandito = ""
            }
            Bottone {
                testo: radice.t("select_all")
                onPremuto: {
                    var s = {}
                    for (var i = 0; i < muro.nomi.length; i++) s[muro.nomi[i]] = true
                    radice.selezione = s
                }
            }
            Bottone {
                testo: radice.t("clear_selection")
                attivo: radice.selezionati().length > 0
                onPremuto: radice.selezione = ({})
            }
            Bottone {
                testo: radice.tn("summarize", radice.selezionati().length)
                attivo: radice.selezionati().length > 0
                onPremuto: radice.chiedi("riassumi")
            }
            Bottone {
                testo: radice.tn("close_n", radice.chiudibili().length)
                attivo: radice.chiudibili().length > 0
                onPremuto: radice.chiedi("chiudi")
            }
            Bottone {
                testo: radice.t("open_terminal")
                attivo: radice.destinatario() !== ""
                onPremuto: muro.apriTerminale(radice.destinatario())
            }
            Bottone {
                testo: radice.t("language_label") + ": " + (muro.lingue.length ? muro.lingue[radice.idxLingua].nome : "")
                onPremuto: muro.cambiaLingua(muro.lingue[(radice.idxLingua + 1) % muro.lingue.length].code)
            }
        }

        // ---- campo di scrittura: sempre visibile in basso; scrive al destinatario ----
        Rectangle {
            id: campo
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
                    text: radice.destinatario() !== "" ? radice.tn("write_to_short", radice.destinatario()) : ""
                    color: "#5aa9ff"
                    font.pixelSize: 13
                    font.bold: true
                }
            }
        }
        Row {
            z: 60
            x: radice.width - 12 - width
            y: radice.height - 70
            spacing: 6
            Bottone {
                testo: "Esc"
                attivo: radice.destinatario() !== ""
                onPremuto: { muro.tasto(radice.destinatario(), "Escape"); testoCampo.forceActiveFocus() }
            }
            Bottone {
                testo: "Ctrl-C"
                attivo: radice.destinatario() !== ""
                onPremuto: { muro.tasto(radice.destinatario(), "C-c"); testoCampo.forceActiveFocus() }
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
                  : radice.tn("count", muro.nomi.length) + "  ·  " + radice.t("hint")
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

        // ---- griglia ----
        Item {
            id: griglia
            x: 12
            y: 62
            width: radice.width - 24
            height: radice.height - 62 - 84

            // segnaposto: il posto di destinazione, acceso, con il numero della posizione
            Rectangle {
                id: segnaposto
                visible: radice.trascinato !== ""
                width: radice.tileW
                height: radice.tileH
                x: radice.xSlot(Math.max(0, radice.posto))
                y: radice.ySlot(Math.max(0, radice.posto))
                radius: 10
                color: "#12304f"
                border.color: "#5aa9ff"
                border.width: 3
                // alone esterno: si vede anche quando il riquadro trascinato copre il centro
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: -5
                    radius: 14
                    color: "transparent"
                    border.color: "#5aa9ff"
                    border.width: 2
                    opacity: 0.45
                }
            }
            // etichetta della destinazione: sta sopra a tutto, così il riquadro trascinato non la copre
            Rectangle {
                visible: segnaposto.visible
                z: 40
                width: testoPosto.implicitWidth + 28
                height: 34
                radius: 17
                color: "#5aa9ff"
                border.color: "#0a0b0d"
                border.width: 2
                x: segnaposto.x + (segnaposto.width - width) / 2
                y: segnaposto.y + segnaposto.height - height - 10
                Text {
                    id: testoPosto
                    anchors.centerIn: parent
                    text: "«" + radice.trascinato + "»  →  " + (radice.posto + 1) + " / " + muro.nomi.length + "  ·  " + radice.t("drop_here")
                    color: "#06121f"
                    font.pixelSize: 15
                    font.bold: true
                }
            }

            // una presa unica sulla griglia: lavora in coordinate della griglia (ferme), non dei riquadri che si muovono
            MouseArea {
                id: presa
                anchors.fill: parent
                z: 50
                acceptedButtons: Qt.LeftButton
                hoverEnabled: true
                cursorShape: radice.trascinato !== "" ? Qt.ClosedHandCursor : (suX ? Qt.PointingHandCursor : (suTesta ? Qt.OpenHandCursor : Qt.ArrowCursor))
                property bool suTesta: false        // il puntatore è su un'intestazione: da lì si trascina
                property bool suX: false            // il puntatore è sulla X di chiusura
                property string nomePremuto: ""     // riquadro da trascinare (solo dall'intestazione)
                property string nomeCliccato: ""    // riquadro toccato (per selezionarlo)
                property bool suAvviso: false
                property string nomeX: ""           // X di chiusura premuta su questo riquadro
                property real premX: 0
                property real premY: 0

                // la X sta nei 30 px in alto a destra dell'intestazione
                function dentroX(k, x, y) {
                    return x - radice.xSlot(k) >= radice.tileW - 30 && y - radice.ySlot(k) <= 30
                }

                function riquadroSotto(x, y) {
                    if (radice.ingrandito !== "") return -1
                    for (var k = 0; k < radice.nTotale; k++) {
                        var ix = radice.xSlot(k), iy = radice.ySlot(k)
                        if (x >= ix && x < ix + radice.tileW && y >= iy && y < iy + radice.tileH) return k
                    }
                    return -1
                }

                onPressed: (mouse) => {
                    nomePremuto = ""; nomeCliccato = ""; suAvviso = false; nomeX = ""
                    var k = riquadroSotto(mouse.x, mouse.y)
                    if (k < 0) return
                    var nome = radice.visuale[k]
                    if (nome === "__segnaposto__") return
                    if (dentroX(k, mouse.x, mouse.y)) { nomeX = nome; return }
                    premX = mouse.x; premY = mouse.y
                    nomeCliccato = nome
                    suAvviso = radice.inAllerta(k, mouse.x, mouse.y)
                    var iy = radice.ySlot(k)
                    if (mouse.y - iy <= 30 && !suAvviso) {
                        nomePremuto = nome
                        radice.offX = mouse.x - radice.xSlot(k)
                        radice.offY = mouse.y - iy
                    }
                }

                onPositionChanged: (mouse) => {
                    if (!pressed) {
                        var h = riquadroSotto(mouse.x, mouse.y)
                        var x = h >= 0 && dentroX(h, mouse.x, mouse.y)
                        var t = h >= 0 && !x && mouse.y - radice.ySlot(h) <= 30 && !radice.inAllerta(h, mouse.x, mouse.y)
                        if (x !== suX) suX = x
                        if (t !== suTesta) suTesta = t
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

                // doppio clic: ingrandisce il riquadro; un altro doppio clic torna al muro
                onDoubleClicked: (mouse) => {
                    if (radice.ingrandito !== "") { radice.ingrandito = ""; return }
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
                    nomePremuto = ""; nomeCliccato = ""
                }
                onExited: { suTesta = false; suX = false }

                // rotella: scorre il testo del riquadro sotto il puntatore (su = più vecchie righe)
                onWheel: (wheel) => {
                    var nome = radice.ingrandito !== "" ? radice.ingrandito : ""
                    if (nome === "") {
                        var k = riquadroSotto(wheel.x, wheel.y)
                        if (k < 0) return
                        nome = radice.visuale[k]
                        if (nome === "__segnaposto__") return
                    }
                    var passi = Math.round(wheel.angleDelta.y / 120) * 3
                    if (passi !== 0) radice.scorri(nome, passi)
                    wheel.accepted = true
                }

                onReleased: (mouse) => {
                    if (nomeX !== "") {
                        var kx = riquadroSotto(mouse.x, mouse.y)
                        if (kx >= 0 && radice.visuale[kx] === nomeX && dentroX(kx, mouse.x, mouse.y)) radice.chiediChiudi(nomeX)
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
                    if (radice.destinatario() !== "") testoCampo.forceActiveFocus()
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
                    width: zoom ? griglia.width : radice.tileW
                    height: zoom ? griglia.height : radice.tileH
                    x: inTrascinamento ? radice.trasciX : (zoom ? 0 : radice.xSlot(Math.max(0, idx)))
                    y: inTrascinamento ? radice.trasciY : (zoom ? 0 : radice.ySlot(Math.max(0, idx)))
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
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: tile.liv === 4 ? "✖" : "⚠"
                                    color: tile.colAllerta
                                    font.pixelSize: 28
                                }
                                Text {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: tile.liv === 4 ? radice.t("dead_alert") : radice.tn("wait_min", tile.d.attesa_min || 0)
                                    color: tile.colAllerta
                                    font.pixelSize: 15
                                    font.bold: true
                                }
                            }
                            // il ritmo cresce con il livello: periodo ridotto, opacità minima più bassa
                            SequentialAnimation on opacity {
                                running: allerta.visible
                                loops: Animation.Infinite
                                NumberAnimation { from: tile.minOp; to: 1.0; duration: tile.periodo / 2; easing.type: Easing.InOutSine }
                                NumberAnimation { from: 1.0; to: tile.minOp; duration: tile.periodo / 2; easing.type: Easing.InOutSine }
                            }
                        }
                    }
                }
            }
        }
    }
}

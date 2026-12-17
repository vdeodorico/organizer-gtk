import QtQuick
import QtQuick.Window

Window {
    id: finestra
    width: 1440
    height: 900
    visible: true
    title: radice.t("app_title")
    color: "#0a0b0d"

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
            if (d.stato === "finita") return t("state_done")
            if (d.stato === "attesa") return (d.attesa_min || 0) > 0 ? tn("wait_min", d.attesa_min) : t("state_wait")
            return t("state_work")
        }

        // il clic sull'avviso lo riconosce: si trova dalle coordinate della griglia
        function inAllerta(k, x, y) {
            var nome = visuale[k]
            if (!nome || nome === "__segnaposto__") return false
            if (livello(muro.dati[nome]) === 0) return false
            var w = Math.min(300, tileW - 16), h = 124
            var ax = xSlot(k) + (tileW - w) / 2, ay = ySlot(k) + (tileH - h) / 2
            return x >= ax && x <= ax + w && y >= ay && y <= ay + h
        }

        function alterna(n) {
            var s = {}
            for (var k in selezione) s[k] = selezione[k]
            if (s[n]) delete s[n]; else s[n] = true
            selezione = s
        }
        function selezionati() {
            var r = []
            for (var k in selezione) if (selezione[k] && muro.dati[k]) r.push(k)
            return r
        }
        property bool armato: false
        Timer {
            id: armaTimer
            interval: 5000
            onTriggered: radice.armato = false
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
            height: 30
            radius: 6
            width: etichetta.implicitWidth + 28
            color: attivo ? "#1d2027" : "#14161b"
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
            y: 10
            spacing: 8
            Repeater {
                model: muro.schede
                delegate: Rectangle {
                    required property string modelData
                    width: testoScheda.implicitWidth + 28
                    height: 30
                    radius: 6
                    color: muro.scheda === modelData ? "#1d2027" : "transparent"
                    border.color: muro.scheda === modelData ? "#5aa9ff" : "#2c313b"
                    Text {
                        id: testoScheda
                        anchors.centerIn: parent
                        text: modelData === "Tutte" ? radice.t("tab_all") : modelData
                        color: "#e6e8ec"
                        font.pixelSize: 14
                        font.bold: muro.scheda === modelData
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: muro.scegli(modelData)
                    }
                }
            }
        }

        Row {
            id: comandi
            anchors.right: parent.right
            anchors.rightMargin: 12
            y: 10
            spacing: 8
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
                // invio in due tempi: il primo clic arma, il secondo (entro 5 s) invia
                testo: radice.armato ? radice.tn("summarize_confirm", radice.selezionati().length)
                                     : radice.tn("summarize", radice.selezionati().length)
                attivo: radice.selezionati().length > 0
                onPremuto: {
                    if (!radice.armato) {
                        radice.armato = true
                        armaTimer.restart()
                        return
                    }
                    radice.armato = false
                    armaTimer.stop()
                    muro.riassumiEReset(radice.selezionati().join(","))
                    radice.selezione = ({})
                }
            }
            Bottone {
                testo: radice.t("language_label") + ": " + (muro.lingue.length ? muro.lingue[radice.idxLingua].nome : "")
                onPremuto: muro.cambiaLingua(muro.lingue[(radice.idxLingua + 1) % muro.lingue.length].code)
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
            y: 52
            width: radice.width - 24
            height: radice.height - 52 - 30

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
                cursorShape: radice.trascinato !== "" ? Qt.ClosedHandCursor : (suTesta ? Qt.OpenHandCursor : Qt.ArrowCursor)
                property bool suTesta: false        // il puntatore è su un'intestazione: da lì si trascina
                property string nomePremuto: ""     // riquadro da trascinare (solo dall'intestazione)
                property string nomeCliccato: ""    // riquadro toccato (per selezionarlo)
                property bool suAvviso: false
                property real premX: 0
                property real premY: 0

                function riquadroSotto(x, y) {
                    for (var k = 0; k < radice.nTotale; k++) {
                        var ix = radice.xSlot(k), iy = radice.ySlot(k)
                        if (x >= ix && x < ix + radice.tileW && y >= iy && y < iy + radice.tileH) return k
                    }
                    return -1
                }

                onPressed: (mouse) => {
                    nomePremuto = ""; nomeCliccato = ""; suAvviso = false
                    var k = riquadroSotto(mouse.x, mouse.y)
                    if (k < 0) return
                    var nome = radice.visuale[k]
                    if (nome === "__segnaposto__") return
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
                        var t = h >= 0 && mouse.y - radice.ySlot(h) <= 30 && !radice.inAllerta(h, mouse.x, mouse.y)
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

                onCanceled: {
                    radice.annullaTrascinamento()
                    nomePremuto = ""; nomeCliccato = ""
                }
                onExited: suTesta = false

                onReleased: (mouse) => {
                    if (radice.trascinato !== "") {
                        if (radice.posto >= 0) muro.sposta(radice.trascinato, radice.posto)
                    } else if (nomeCliccato !== "") {
                        var k = riquadroSotto(mouse.x, mouse.y)
                        if (k >= 0 && suAvviso && radice.inAllerta(k, mouse.x, mouse.y)) {
                            muro.riconosci(nomeCliccato)
                        } else if (Math.hypot(mouse.x - premX, mouse.y - premY) < 6) {
                            radice.alterna(nomeCliccato)
                        }
                    }
                    radice.annullaTrascinamento()
                    nomePremuto = ""
                    nomeCliccato = ""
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

                    width: radice.tileW
                    height: radice.tileH
                    x: inTrascinamento ? radice.trasciX : radice.xSlot(Math.max(0, idx))
                    y: inTrascinamento ? radice.trasciY : radice.ySlot(Math.max(0, idx))
                    // sollevato: 1 mentre si trascina, torna a 0 dopo il rilascio (resta sopra finché atterra)
                    property real sollevato: inTrascinamento ? 1 : 0
                    Behavior on sollevato { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                    z: sollevato > 0 ? 20 : 1
                    visible: idx >= 0 || inTrascinamento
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
                            Row {
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.right: parent.right
                                anchors.rightMargin: 10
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
                            text: tile.d.anteprima ? tile.d.anteprima.join("\n") : ""
                            color: "#c9d1dc"
                            font.family: "monospace"
                            font.pixelSize: 12
                            wrapMode: Text.NoWrap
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
                            width: Math.min(300, tile.width - 16)
                            height: 124
                            radius: 24
                            color: "#0f1116"
                            border.width: 2
                            border.color: tile.colAllerta
                            visible: tile.liv > 0
                            Column {
                                anchors.centerIn: parent
                                spacing: 2
                                Text {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: tile.liv === 4 ? "✖" : "⚠"
                                    color: tile.colAllerta
                                    font.pixelSize: 52
                                }
                                Text {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: tile.liv === 4 ? radice.t("dead_alert") : radice.tn("wait_min", tile.d.attesa_min || 0)
                                    color: tile.colAllerta
                                    font.pixelSize: 20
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

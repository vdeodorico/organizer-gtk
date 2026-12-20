"""Prova di mouse e tastiera sul muro, con eventi sintetici (QTest) in una finestra offscreen.

Non tocca il display reale: niente xdotool, niente clic sul tuo schermo. Le sessioni sono di prova,
su socket tmux isolato e cartella dati temporanea. Gli eventi arrivano alla finestra QML come
quelli di una persona, ma non passano dal sistema di finestre: per la prova con mouse vero serve
un display dedicato (es. Xvfb).

    python3 tests/prova_mouse.py [cartella_uscita] sette

Usare l'insieme «sette»: il passo Shift + rotella richiede una griglia più alta della finestra.
Con «tre» quel passo fallisce di proposito: la griglia non scorre.
"""
import os
import sys
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
USCITA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(os.environ.get("TMPDIR", "/tmp"))
INSIEME = sys.argv[2] if len(sys.argv) > 2 else "tre"
LARGHEZZA, ALTEZZA = 1440, 900
sys.argv = [sys.argv[0], str(USCITA), str(LARGHEZZA), str(ALTEZZA), INSIEME]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prova_visiva as pv  # noqa: E402  (ambiente isolato, sessioni di prova, funzione fine)

from PySide6.QtCore import QPoint, QUrl, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
import organizer_qt as qt  # noqa: E402

ESITI = []
ORIGINE = QPoint(12, 62)   # angolo della griglia nella finestra (vedi Muro.qml)


def esito(nome, ok, dettaglio=""):
    ESITI.append((nome, ok))
    print(("OK      " if ok else "FALLITO ") + nome + (f"  [{dettaglio}]" if dettaglio else ""), flush=True)


def main():
    pv.prepara(INSIEME)
    app = QGuiApplication(sys.argv[:1])
    muro = qt.Muro()
    motore = QQmlApplicationEngine()
    motore.rootContext().setContextProperty("muro", muro)
    motore.load(QUrl.fromLocalFile(str(pv.REPO / "app" / "Muro.qml")))
    finestra = motore.rootObjects()[0]
    finestra.resize(LARGHEZZA, ALTEZZA)
    finestra.show()
    finestra.requestActivate()
    muro.avvia()

    def attendi(s):
        fine_t = time.time() + s
        while time.time() < fine_t:
            app.processEvents()
            time.sleep(0.02)

    attendi(2.5)
    radice = next(i for i in finestra.findChildren(QQuickItem) if i.property("bersaglio") is not None)

    def stato(prop):
        v = radice.property(prop)
        return v.toVariant() if hasattr(v, "toVariant") else v

    def selezionati():
        return {k for k, v in dict(stato("selezione") or {}).items() if v}

    def riquadri():
        return muro.geometria(len(muro.nomi), LARGHEZZA - 24, ALTEZZA - 146)["riquadri"]

    def punto(nome, dx, dy):
        r = riquadri()[list(muro.nomi).index(nome)]
        return ORIGINE + QPoint(int(r["x"] + dx), int(r["y"] + dy))

    def corpo(nome):
        r = riquadri()[list(muro.nomi).index(nome)]
        return punto(nome, r["w"] / 2, r["h"] - 25)

    def intestazione(nome):
        return punto(nome, 60, 15)

    def schermata(nome):
        finestra.grabWindow().save(str(USCITA / f"mouse_{nome}.png"))

    prima = list(muro.nomi)
    basic, t07, ader = "basic", "t07", "ader"

    # 1. clic su basic: destinatario della scrittura
    QTest.mouseClick(finestra, Qt.LeftButton, Qt.NoModifier, corpo(basic))
    attendi(0.4)
    esito("clic su basic: destinatario", stato("bersaglio") == basic, f"bersaglio={stato('bersaglio')}")

    # 2. Ctrl+clic su t07: amplia la selezione, il destinatario non cambia
    QTest.mouseClick(finestra, Qt.LeftButton, Qt.ControlModifier, corpo(t07))
    attendi(0.4)
    esito("Ctrl+clic: destinatario resta basic", stato("bersaglio") == basic, f"bersaglio={stato('bersaglio')}")
    esito("Ctrl+clic: selezione contiene basic e t07", {basic, t07} <= selezionati(), str(sorted(selezionati())))

    # 3. trascinamento annullato con Esc
    QTest.mousePress(finestra, Qt.LeftButton, Qt.NoModifier, intestazione(ader))
    attendi(0.1)
    for i in range(1, 12):
        QTest.mouseMove(finestra, intestazione(ader) + QPoint(i * 12, i * 14))
        attendi(0.02)
    attendi(0.2)
    esito("trascinamento: parte dall'intestazione", stato("trascinato") == ader, f"trascinato={stato('trascinato')}")
    schermata("trascinamento")
    QTest.keyClick(finestra, Qt.Key_Escape)
    attendi(0.2)
    QTest.mouseRelease(finestra, Qt.LeftButton, Qt.NoModifier, intestazione(ader) + QPoint(132, 154))
    attendi(0.3)
    esito("Esc annulla il trascinamento", stato("trascinato") == "" and list(muro.nomi) == prima,
          f"ordine invariato={list(muro.nomi) == prima}")

    # 4. trascinamento completato: ader va sul riquadro di t07
    QTest.mousePress(finestra, Qt.LeftButton, Qt.NoModifier, intestazione(ader))
    arrivo = corpo(t07)
    partenza = intestazione(ader)
    for i in range(1, 15):
        QTest.mouseMove(finestra, partenza + (arrivo - partenza) * i / 14)
        attendi(0.02)
    QTest.mouseRelease(finestra, Qt.LeftButton, Qt.NoModifier, arrivo)
    attendi(0.8)
    esito("rilascio: ader cambia posto", list(muro.nomi) != prima, f"prima={prima} dopo={list(muro.nomi)}")

    # 5. passaggio sull'avviso: durata precisa
    if ader in muro.nomi:
        QTest.mouseMove(finestra, corpo(ader))
        attendi(0.4)
        esito("passaggio sull'avviso: durata precisa", stato("sotto") == ader, f"sotto={stato('sotto')}")

    # 6. F11: schermo intero e ritorno
    era = finestra.visibility()
    QTest.keyClick(finestra, Qt.Key_F11)
    attendi(0.5)
    esito("F11 cambia la modalità della finestra", finestra.visibility() != era,
          f"{era} -> {finestra.visibility()}")
    QTest.keyClick(finestra, Qt.Key_F11)
    attendi(0.5)

    # 7. Invio senza dialogo aperto non chiude nulla
    QTest.mouseClick(finestra, Qt.LeftButton, Qt.NoModifier, corpo(basic))
    attendi(0.3)
    QTest.keyClick(finestra, Qt.Key_Return)
    attendi(0.4)
    esito("Invio senza dialogo aperto non chiude nulla", len(muro.nomi) == len(prima), f"sessioni={len(muro.nomi)}")

    # 8. Shift + rotella: la griglia scorre quando è più alta della finestra
    from PySide6.QtCore import QCoreApplication, QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtQuick import QQuickItem as _Item
    finestra.resize(1100, 560)              # con sette riquadri la griglia supera l'altezza
    attendi(0.6)
    scorritori = [i for i in finestra.findChildren(_Item) if i.property("contentHeight") is not None
                  and i.property("contentY") is not None]
    griglia = max(scorritori, key=lambda i: i.property("height"))   # la griglia è il più alto (le schede sono basse)
    altezza_vista = griglia.property("height")
    alt_contenuto = griglia.property("contentHeight")
    esito("griglia più alta della finestra", alt_contenuto > altezza_vista,
          f"contenuto {alt_contenuto:.0f} > vista {altezza_vista:.0f}")
    prima_y = griglia.property("contentY")
    punto = QPointF(300.0, 200.0)
    evento = QWheelEvent(punto, finestra.mapToGlobal(punto.toPoint()), QPoint(0, 0), QPoint(0, -120),
                         Qt.NoButton, Qt.ShiftModifier, Qt.NoScrollPhase, False)
    QCoreApplication.sendEvent(finestra, evento)
    attendi(0.3)
    dopo_y = griglia.property("contentY")
    esito("Shift + rotella fa scorrere la griglia", dopo_y > prima_y, f"contentY {prima_y:.0f} -> {dopo_y:.0f}")
    finestra.resize(LARGHEZZA, ALTEZZA)
    attendi(0.4)

    schermata("fine")
    print(f"\n{sum(ok for _, ok in ESITI)}/{len(ESITI)} verifiche riuscite", flush=True)
    pv.fine(0 if all(ok for _, ok in ESITI) else 1)


if __name__ == "__main__":
    main()

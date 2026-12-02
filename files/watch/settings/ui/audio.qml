import QtQuick
import QtQuick.Layouts
import org.kde.bigscreen as Bigscreen
import org.kde.kirigami as Kirigami

Bigscreen.ScrollablePage {
    id: root
    title: qsTr("Audio & Captions")
    background: Rectangle { color: Kirigami.Theme.backgroundColor }
    implicitWidth: 900
    implicitHeight: 620
    leftPadding: Kirigami.Units.gridUnit * 2
    rightPadding: leftPadding
    topPadding: leftPadding
    bottomPadding: leftPadding

    onActiveFocusChanged: if (activeFocus && !controls.activeFocus)
        controls.firstControl.forceActiveFocus()

    MediaControls {
        id: controls
        menuItem: root.KeyNavigation.left
    }
}

// SPDX-License-Identifier: GPL-2.0-or-later
// Output-only surface: no controls, keyboard grab, pointer handling, or SRT support.
import QtQuick
import QtQuick.Window
import org.kde.layershell as LayerShell
import org.kde.plasma.workspace.dbus as DBus

Window {
    id: window
    objectName: "cinephageLiveCaptionWindow"
    title: "Live captions"
    property bool menuOpen: false
    readonly property int captionSize: remote.properties.WindowSize || 60
    readonly property string captionText: remote.properties.Text || ""
    visible: service.registered && remote.properties.Enabled === true && captionText.length > 0 && !menuOpen
    width: Math.round(Screen.width * captionSize / 100)
    height: captionLabel.implicitHeight + 24 + Math.round(Screen.height * 0.055)
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus

    LayerShell.Window.scope: "cinephage-live-captions"
    LayerShell.Window.anchors: LayerShell.Window.AnchorBottom
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
    LayerShell.Window.activateOnShow: false

    DBus.DBusServiceWatcher {
        id: service
        busType: DBus.BusType.Session
        watchedService: "org.cinephage.Controls"
        onRegisteredChanged: if (registered) remote.updateAll()
    }
    DBus.Properties {
        id: remote
        busType: DBus.BusType.Session
        service: "org.cinephage.Controls"
        path: "/org/cinephage/Controls"
        iface: "org.cinephage.Controls"
    }
    Rectangle {
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(window.width, Math.ceil(captionLabel.paintedWidth) + 40)
        height: captionLabel.implicitHeight + 24
        radius: 8
        color: "#E6101212"
    }
    Text {
        id: captionLabel
        anchors.horizontalCenter: parent.horizontalCenter
        y: 12
        width: parent.width - 40
        text: window.captionText
        textFormat: Text.PlainText
        font.pixelSize: Math.round(24 + (window.captionSize - 30) * 0.4)
        font.weight: Font.DemiBold
        color: "#f5f6f2"
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        maximumLineCount: 3
        elide: Text.ElideLeft
    }
}

// SPDX-License-Identifier: GPL-2.0-or-later
// Native controls in the Windows-key sidebar. No secondary popup.
import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.plasma.workspace.dbus as DBus

ColumnLayout {
    id: root
    spacing: 6
    property Item previousItem
    property Item nextItem
    readonly property alias firstControl: liveSwitch
    readonly property alias lastControl: findSrt
    readonly property bool liveEnabled: remote.properties.Enabled === true
    readonly property int windowSize: remote.properties.WindowSize || 60
    readonly property string audioMode: remote.properties.AudioMode || "unknown"
    property string errorMessage: ""
    signal closeRequested()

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
    function call(member, args, signature) {
        DBus.SessionBus.asyncCall({
            service: "org.cinephage.Controls", path: "/org/cinephage/Controls",
            iface: "org.cinephage.Controls", member: member,
            arguments: args || [], signature: "(" + (signature || "") + ")"
        }, function(reply) { root.errorMessage = ""; remote.updateAll(); },
           function(error) { root.errorMessage = error.error.message; console.warn("Cinephage controls:", error.error.message); });
    }
    Connections {
        target: root.Window.window
        function onVisibleChanged() {
            if (root.Window.window.visible && service.registered) root.call("RefreshAudio", [], "");
        }
    }
    function audioIndex() { return ({off: 0, night: 1, pure: 2})[root.audioMode] ?? -1; }

    QQC2.SwitchDelegate {
        id: liveSwitch
        objectName: "cinephageLiveCaptions"
        Layout.fillWidth: true
        text: "Live captions"
        font.pixelSize: 22
        font.weight: Font.DemiBold
        enabled: service.registered
        checked: root.liveEnabled
        KeyNavigation.up: root.previousItem
        KeyNavigation.down: sizeSlider
        onClicked: {
            root.call("SetEnabled", [checked], "b");
            checked = Qt.binding(() => root.liveEnabled);
        }
    }
    QQC2.Label {
        Layout.fillWidth: true
        text: root.errorMessage || (service.registered ? (remote.properties.Status || "Off") : "Caption service unavailable")
        visible: text !== "Off"
        font.pixelSize: 17
        color: root.errorMessage ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.disabledTextColor
        wrapMode: Text.WordWrap
        maximumLineCount: 2
        elide: Text.ElideRight
    }
    RowLayout {
        Layout.fillWidth: true
        QQC2.Label {
            Layout.fillWidth: true
            text: "Caption width"
            font.pixelSize: 19
        }
        QQC2.Label {
            text: Math.round(sizeSlider.value) + "%"
            font.pixelSize: 19
            font.weight: Font.DemiBold
        }
    }
    QQC2.Slider {
        id: sizeSlider
        objectName: "cinephageCaptionSize"
        Layout.fillWidth: true
        from: 30
        to: 90
        stepSize: 5
        enabled: service.registered
        value: root.windowSize
        KeyNavigation.up: liveSwitch
        KeyNavigation.down: audioSelector
        onMoved: sizeCommit.restart()
        Accessible.name: "Caption window size"
    }
    Timer {
        id: sizeCommit
        interval: 150
        onTriggered: root.call("SetWindowSize", [Math.round(sizeSlider.value)], "i")
    }
    Binding {
        target: sizeSlider
        property: "value"
        value: root.windowSize
        when: !sizeSlider.pressed && !sizeCommit.running
        restoreMode: Binding.RestoreBindingOrValue
    }
    QQC2.Label {
        Layout.fillWidth: true
        text: "Audio mode"
        font.pixelSize: 19
        font.weight: Font.DemiBold
        Layout.topMargin: 4
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        QQC2.ComboBox {
            id: audioSelector
            objectName: "cinephageAudioMode"
            Layout.fillWidth: true
            model: ["Off", "Night Listening", "Pure Music"]
            currentIndex: root.audioIndex()
            displayText: remote.properties.Busy === true ? "Applying…" : (currentIndex < 0 ? "Custom / unavailable" : currentText)
            enabled: service.registered && remote.properties.Busy !== true
            font.pixelSize: 19
            KeyNavigation.up: sizeSlider
            KeyNavigation.down: findSrt
            KeyNavigation.right: disableAudio
            onActivated: (index) => {
                root.call("SetAudioMode", [["off", "night", "pure"][index]], "s");
                currentIndex = Qt.binding(() => root.audioIndex());
            }
            Accessible.name: "Audio mode"
        }
        QQC2.Button {
            id: disableAudio
            objectName: "cinephageAudioOff"
            text: "Bypass"
            Accessible.name: "Bypass audio effects"
            flat: true
            enabled: service.registered && remote.properties.Busy !== true
            KeyNavigation.left: audioSelector
            KeyNavigation.up: sizeSlider
            KeyNavigation.down: findSrt
            onClicked: root.call("SetAudioMode", ["off"], "s")
        }
    }
    QQC2.Button {
        id: findSrt
        objectName: "cinephageFindSrt"
        Layout.fillWidth: true
        text: "Find SRT"
        icon.name: "system-search"
        flat: true
        font.pixelSize: 19
        KeyNavigation.up: audioSelector
        KeyNavigation.down: root.nextItem
        onClicked: {
            root.call("FindSrt", [], "");
            root.closeRequested();
        }
    }
}

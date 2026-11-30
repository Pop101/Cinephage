import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.bigscreen as Bigscreen

Bigscreen.ScrollablePage {
    id: root
    title: "Streaming services"
    background: Rectangle { color: Kirigami.Theme.backgroundColor }
    implicitWidth: 900
    implicitHeight: 620
    leftPadding: Kirigami.Units.gridUnit * 2
    rightPadding: leftPadding
    topPadding: leftPadding
    bottomPadding: leftPadding

    onActiveFocusChanged: {
        if (activeFocus) manageButton.forceActiveFocus();
    }

    ColumnLayout {
        spacing: Kirigami.Units.gridUnit

        Bigscreen.ButtonDelegate {
            id: manageButton
            text: "Manage Services"
            icon.name: "view-list-details"
            Layout.fillWidth: true
            KeyNavigation.down: serviceCount
            onClicked: kcm.manageServices()
        }

        RowLayout {
            spacing: Kirigami.Units.gridUnit
            Layout.fillWidth: true
            QQC2.Label {
                text: "Weekly picks in Watch"
                color: Kirigami.Theme.textColor
                Layout.fillWidth: true
                font.pixelSize: 26
                font.weight: Font.DemiBold
                wrapMode: Text.WordWrap
            }
            QQC2.SpinBox {
                id: serviceCount
                objectName: "fmhyServiceCount"
                Accessible.name: "Number of weekly picks in Watch"
                from: 1
                to: 50
                value: kcm.count
                editable: false
                enabled: !kcm.busy
                font.pixelSize: 30
                Layout.preferredWidth: 240
                Layout.preferredHeight: 64
                onValueModified: kcm.count = value
                KeyNavigation.up: manageButton
                KeyNavigation.down: refreshButton
                Keys.priority: Keys.BeforeItem
                Keys.onLeftPressed: function(event) {
                    if (value > from) { value--; kcm.count = value; }
                    event.accepted = true;
                }
                Keys.onRightPressed: function(event) {
                    if (value < to) { value++; kcm.count = value; }
                    event.accepted = true;
                }
                Keys.onDownPressed: function(event) {
                    refreshButton.forceActiveFocus();
                    event.accepted = true;
                }
            }
        }

        QQC2.Label {
            text: "Use the left and right arrows to change the count. It saves automatically."
            color: Kirigami.Theme.textColor
            font.pixelSize: 20
            opacity: 0.75
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
        }

        Bigscreen.ButtonDelegate {
            id: refreshButton
            objectName: "fmhyRefreshNow"
            Layout.fillWidth: true
            text: kcm.busy ? "Refreshing…" : "Refresh now"
            icon.name: "view-refresh"
            enabled: !kcm.busy
            onClicked: kcm.refreshNow()
            KeyNavigation.up: serviceCount
            KeyNavigation.left: root.KeyNavigation.left
        }

        QQC2.Label {
            text: kcm.status
            color: Kirigami.Theme.textColor
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            font.pixelSize: 22
        }

        QQC2.Label {
            text: "Each refresh replaces the weekly picks. Your saved services keep their place in Watch."
            color: Kirigami.Theme.textColor
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            font.pixelSize: 20
            opacity: 0.75
        }
    }

    Connections {
        target: kcm
        function onCountChanged() { serviceCount.value = kcm.count; }
    }
}

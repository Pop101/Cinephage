import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.plasma.workspace.dbus as DBus

Controls.Button {
    id: hero
    property Item navigationUp
    property Item navigationDown
    property var item: JSON.parse(ready.registered ? (remote.properties.Hero || "{}") : "{}")
    signal openTitle(string key)
    visible: !!item.id
    implicitHeight: Math.round(Math.max(200, Math.min(width * 0.215, 315)))
    hoverEnabled: true
    text: item.title || ""
    Accessible.name: title.text + ", " + action.text
    onClicked: openTitle(item.id)
    KeyNavigation.up: navigationUp
    KeyNavigation.down: navigationDown
    Keys.onReturnPressed: event => { if (!event.isAutoRepeat) hero.clicked(); event.accepted = true; }
    Keys.onEnterPressed: event => { if (!event.isAutoRepeat) hero.clicked(); event.accepted = true; }
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Select && !event.isAutoRepeat) {
            hero.clicked();
            event.accepted = true;
        }
    }

    DBus.DBusServiceWatcher {
        id: ready
        busType: DBus.BusType.Session
        watchedService: "org.cinephage.RecentTitles"
        onRegisteredChanged: if (registered) remote.updateAll()
    }

    DBus.Properties {
        id: remote
        busType: DBus.BusType.Session
        service: "org.cinephage.RecentTitles"
        path: "/org/cinephage/RecentTitles"
        iface: "org.cinephage.RecentTitles"
    }

    background: Rectangle {
        radius: 12
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "#211d1b" }
            GradientStop { position: 1; color: hero.hovered ? "#513727" : "#38291f" }
        }
        border.width: hero.activeFocus ? 3 : 0
        border.color: "#f6c177"
    }

    contentItem: RowLayout {
        anchors.fill: parent
        anchors.margins: 24
        spacing: 24

        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            spacing: 8
            Text {
                text: qsTr("Last watched")
                font.family: "Inter"
                font.pixelSize: 18
                font.weight: Font.DemiBold
                color: "#f6c177"
            }
            Text {
                id: title
                text: hero.item.title || ""
                textFormat: Text.PlainText
                Layout.fillWidth: true
                maximumLineCount: 2
                wrapMode: Text.Wrap
                elide: Text.ElideRight
                font.family: "Inter"
                font.pixelSize: Math.round(Math.max(28, Math.min(hero.width * 0.037, 52)))
                font.weight: Font.Bold
                color: "#f5f6f2"
            }
            Text {
                Layout.fillWidth: true
                text: hero.item.source || ""
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.family: "Inter"
                font.pixelSize: 18
                color: "#c1b6ac"
            }
            Rectangle {
                Layout.topMargin: 8
                implicitWidth: action.implicitWidth + 28
                implicitHeight: action.implicitHeight + 14
                radius: 6
                color: "#f6c177"
                Text {
                    id: action
                    anchors.centerIn: parent
                    text: hero.item.resume ? qsTr("Resume at %1").arg(hero.item.resume) : qsTr("Open title")
                    font.family: "Inter"
                    font.pixelSize: 18
                    font.weight: Font.DemiBold
                    color: "#261a11"
                }
            }
        }

        Item {
            Layout.fillHeight: true
            Layout.preferredWidth: hero.width * 0.28
            Image {
                id: poster
                anchors.fill: parent
                anchors.bottomMargin: credit.visible ? credit.height + 4 : 0
                source: hero.item.art || ""
                asynchronous: true
                fillMode: Image.PreserveAspectFit
                sourceSize.height: 520
            }
            Text {
                id: credit
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                visible: poster.status === Image.Ready && !!hero.item.credit
                text: qsTr("MoviePosterDB")
                color: "#d8c9b9"
                font.family: "Inter"
                font.pixelSize: 12
                font.underline: true
                TapHandler { onTapped: Qt.openUrlExternally(hero.item.credit) }
            }
            Text {
                anchors.centerIn: parent
                visible: poster.status !== Image.Ready
                text: "▷"
                font.pixelSize: hero.height * 0.38
                color: "#997349"
            }
        }
    }
}

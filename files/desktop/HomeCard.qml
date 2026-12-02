// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import org.kde.kirigami as Kirigami

Item {
    id: root
    required property Item control

    Rectangle {
        id: card
        width: root.control.cardWidth
        height: root.control.cardHeight
        readonly property int inset: Math.round(Math.min(24, Math.max(12, width * 0.065)))
        radius: 10
        color: root.control.isCurrent ? "#3a2e24" : (root.control.hovered ? "#2d2825" : root.control.tileColor)
        border.width: root.control.isCurrent ? 3 : 0
        border.color: "#f6c177"
        Behavior on color { ColorAnimation { duration: 120 } }

        // A lifted favorite keeps its focus cue during reordering.
        opacity: root.control.lifted ? 0.8 : 1

        Image {
            anchors.fill: parent
            anchors.margins: card.border.width
            visible: status === Image.Ready
            source: root.control.artwork.length ? "file://" + root.control.artwork : ""
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
        }

        Item {
            id: cover
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: shortcutName.top
            anchors.margins: card.inset
            anchors.bottomMargin: 8
            visible: root.control.isShortcut

            ShortcutArt {
                id: illustration
                anchors.fill: parent
                shortcutId: root.control.shortcutId
                ink: root.control.isCurrent ? "#f6c177" : "#c1b6ac"
            }
            Kirigami.Icon {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(parent.height, 48)
                height: width
                visible: !illustration.available
                source: root.control.iconImage || root.control.icon.name
            }
        }

        Controls.Label {
            id: shortcutName
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: card.inset
            visible: root.control.isShortcut
            text: root.control.text
            textFormat: Text.PlainText
            color: "#f5f6f2"
            font.family: "Inter"
            font.pixelSize: Math.round(Math.max(19, Math.min(card.width * 0.094, 32)))
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }

        RowLayout {
            anchors.fill: parent
            anchors.margins: card.inset
            spacing: card.inset
            visible: !root.control.isShortcut

            Kirigami.Icon {
                Layout.preferredWidth: Math.min(48, card.height * 0.42)
                Layout.preferredHeight: Layout.preferredWidth
                source: root.control.iconImage || root.control.icon.name
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 2
                Controls.Label {
                    Layout.fillWidth: true
                    text: root.control.text
                    textFormat: Text.PlainText
                    color: "#f5f6f2"
                    font.family: "Inter"
                    font.pixelSize: Math.round(Math.max(17, Math.min(card.width * 0.078, 25)))
                    font.weight: Font.Medium
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }
                Controls.Label {
                    Layout.fillWidth: true
                    visible: root.control.showSource === true
                    text: visible ? root.control.subtitle : ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: "#c1b6ac"
                    font.family: "Inter"
                    font.pixelSize: Math.max(14, Math.round(card.width * 0.053))
                }
            }
        }

        Controls.Label {
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.topMargin: 5
            anchors.rightMargin: card.inset
            visible: root.control.running
            text: i18n("Running")
            color: "#d8c9b9"
            font.pixelSize: 14
        }

        Rectangle {
            // The long-press menu opens at the end of this progress line.
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            anchors.leftMargin: card.inset
            anchors.bottomMargin: 4
            width: (parent.width - card.inset * 2) * root.control.pressedFactor
            height: 3
            radius: 1.5
            visible: root.control.pressedFactor > 0.25
            color: "#f6c177"
        }
    }
}

// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick

Rectangle {
    id: root
    property int stage
    color: "#111010"

    Text {
        id: wordmark
        anchors.centerIn: parent
        text: "Cinephage"
        color: "#f5f6f2"
        font.family: "Inter"
        font.pixelSize: Math.round(Math.max(32, Math.min(root.width * 0.047, 80)))
        font.weight: Font.Bold
        opacity: root.stage >= 5 ? 0 : 1
        Behavior on opacity { NumberAnimation { duration: 160 } }
    }
}

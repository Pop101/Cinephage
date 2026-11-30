// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import QtQuick.Shapes

Item {
    id: root
    required property string shortcutId
    required property color ink
    readonly property string drawing: {
        switch (shortcutId) {
        case "cinephage-watch.desktop": // A film frame with its projection triangle.
            return "M9 12 H79 Q84 12 84 17 V55 Q84 60 79 60 H9 Q4 60 4 55 V17 Q4 12 9 12 Z M35 24 L56 36 35 48 Z M15 4 H84 Q92 4 92 12 V48";
        case "ytmusic.desktop": // A record partly drawn from its sleeve.
            return "M5 12 H51 V61 H5 Z M54 11 A25 25 0 1 1 54 61 M54 19 A17 17 0 0 1 54 53 M54 28 A8 8 0 0 1 54 44 M11 53 L43 21";
        case "cinephage-subtitles.desktop":
            return "M12 12 H78 Q84 12 84 18 V48 Q84 54 78 54 H34 L20 64 V54 H12 Q6 54 6 48 V18 Q6 12 12 12 Z M20 29 H41 M48 29 H70 M20 39 H34 M41 39 H61";
        case "cinephage-audio-modes.desktop":
            return "M9 30 V42 M21 20 V52 M33 9 V63 M45 26 V46 M57 15 V57 M69 21 V51 M81 31 V41";
        case "cinephage-settings.desktop":
            return "M8 20 H28 M42 20 H82 M8 48 H52 M66 48 H82 M42 20 A7 7 0 1 1 28 20 A7 7 0 1 1 42 20 Z M66 48 A7 7 0 1 1 52 48 A7 7 0 1 1 66 48 Z";
        default:
            return "";
        }
    }
    readonly property bool available: drawing.length > 0
    visible: available

    Shape {
        width: 96
        height: 72
        transformOrigin: Item.TopLeft
        scale: Math.max(0, Math.min(root.height / height, root.width / width))
        y: (root.height - height * scale) / 2
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeWidth: 2.65
            strokeColor: root.ink
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.drawing }
        }
    }
}

import QtQuick
import QtQuick.Controls as Controls
import org.kde.plasma.plasma5support as Plasma5Support

Controls.Label {
    id: root
    property string address: ""
    readonly property string command: "/run/current-system/sw/bin/cinephage-local-address"

    text: address ? qsTr("IP %1").arg(address) : qsTr("No local IP")
    textFormat: Text.PlainText
    horizontalAlignment: Text.AlignRight
    elide: Text.ElideRight
    color: "#cdd1cb"
    font.family: "Inter"
    font.weight: Font.DemiBold

    Plasma5Support.DataSource {
        id: executable
        engine: "executable"
        onNewData: function(source, data) {
            root.address = data["exit code"] === 0 ? data["stdout"].trim() : "";
            disconnectSource(source);
        }
    }

    Timer {
        interval: 5000
        repeat: true
        running: root.visible
        triggeredOnStart: true
        onTriggered: {
            if (executable.connectedSources.length === 0) {
                executable.connectSource(root.command);
            }
        }
    }
}

import QtQuick
import org.kde.plasma.workspace.dbus as DBus
import "delegates" as Delegates

DelegateListView {
    id: shelf
    title: errorText || qsTr("Recently viewed")
    objectName: "cinephageRecentTitles"
    visible: count > 0
    model: ListModel { id: cards }
    property string errorText: ""
    readonly property string snapshot: service.registered ? (remote.properties.Cards || "[]") : "[]"

    DBus.DBusServiceWatcher {
        id: service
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

    onSnapshotChanged: Qt.callLater(reconcile)
    function reconcile() {
        const next = JSON.parse(snapshot);
        const selected = activeFocus && currentIndex >= 0 && currentIndex < cards.count
            ? cards.get(currentIndex).key : "";
        for (let i = 0; i < next.length; ++i) {
            const item = next[i];
            const provider = item.resume ? qsTr("%1 · Resume at %2").arg(item.source).arg(item.resume) : item.source;
            let j = i;
            while (j < cards.count && cards.get(j).key !== item.id) ++j;
            if (j === cards.count) cards.insert(i, {key: item.id, label: item.title, provider: provider});
            else {
                if (j !== i) cards.move(j, i, 1);
                cards.set(i, {key: item.id, label: item.title, provider: provider});
            }
        }
        if (cards.count > next.length) cards.remove(next.length, cards.count - next.length);
        currentIndex = Math.max(0, next.findIndex(item => item.id === selected));
    }
    function open(key) {
        DBus.SessionBus.asyncCall({
            service: remote.service, path: remote.path, iface: remote.iface,
            member: "Open", signature: "(s)", arguments: [key]
        }, function() { shelf.errorText = ""; }, function(error) {
            shelf.errorText = error.error.message || qsTr("Could not reopen this title");
            dismiss.restart();
        });
    }
    Timer { id: dismiss; interval: 5000; onTriggered: shelf.errorText = "" }
    delegate: Delegates.IconDelegate {
        text: model.label
        subtitle: model.provider
        property bool showSource: true
        icon.name: "media-playback-start"
        onClicked: shelf.open(model.key)
        Keys.onReturnPressed: event => { if (!event.isAutoRepeat) click(); event.accepted = true; }
        Keys.onEnterPressed: event => { if (!event.isAutoRepeat) click(); event.accepted = true; }
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Select && !event.isAutoRepeat) { click(); event.accepted = true; }
            else event.accepted = false;
        }
    }
}

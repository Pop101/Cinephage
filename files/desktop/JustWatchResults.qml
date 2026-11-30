import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import QtCore
import org.kde.plasma.workspace.dbus as DBus
import org.kde.bigscreen as Bigscreen
import org.kde.kirigami as Kirigami
import "JustWatch.js" as JustWatch

ColumnLayout {
    id: root
    required property string queryText
    required property Item queryField
    required property Item localResults
    property bool showing: false
    property var request: null
    property var rows: []
    property string status: ""
    property alias searchButton: search
    signal launchRequested(string url, var offer)

    function rememberOffer(offer) {
        if (!offer.source) return;
        DBus.SessionBus.asyncCall({
            service: "org.cinephage.RecentTitles", path: "/org/cinephage/RecentTitles",
            iface: "org.cinephage.RecentTitles", member: "RememberOffer", signature: "(sss)",
            arguments: [offer.url, offer.label, offer.source]
        });
    }

    visible: queryText.trim().length > 0
    onQueryTextChanged: reset()

    Settings {
        id: settings
        location: StandardPaths.writableLocation(StandardPaths.ConfigLocation) + "/cinephage-search.ini"
        category: "JustWatch"
        property string country: Qt.locale().name.split("_")[1] || "US"
    }

    function reset() {
        deadline.stop();
        const pending = request;
        request = null;
        if (pending) pending.abort();
        showing = false;
        rows = [];
        status = "";
    }

    function searchTitles() {
        reset();
        const country = region.text.trim().toUpperCase();
        if (!/^[A-Z]{2}$/.test(country)) {
            status = qsTr("Enter a two-letter country code, such as US or GB.");
            region.forceActiveFocus();
            return;
        }
        settings.country = country;
        const term = queryText.trim();
        if (!term) return;
        const fallback = {label: qsTr("Open this search on JustWatch"), detail: term,
                          url: JustWatch.webSearch(country, term)};
        rows = [fallback];
        showing = true;
        status = qsTr("Looking up offers in %1…").arg(country);
        const pending = new XMLHttpRequest();
        request = pending;
        pending.onreadystatechange = function() {
            if (pending.readyState !== XMLHttpRequest.DONE || request !== pending) return;
            request = null;
            deadline.stop();
            try {
                if (pending.status !== 200) throw new Error("HTTP " + pending.status);
                const found = JustWatch.results(JSON.parse(pending.responseText));
                rows = found.concat([fallback]);
                status = found.length ? qsTr("JustWatch · %1").arg(country) : qsTr("No titles found in %1.").arg(country);
            } catch (error) {
                status = qsTr("Live offers are unavailable. Try the JustWatch website.");
            }
            offers.currentIndex = 0;
        };
        pending.open("POST", JustWatch.endpoint);
        pending.setRequestHeader("Content-Type", "application/json");
        deadline.restart();
        pending.send(JSON.stringify({query: JustWatch.query, variables: {
            country: country, filter: {searchQuery: term, objectTypes: ["MOVIE", "SHOW"]}
        }}));
        offers.currentIndex = 0;
        offers.forceActiveFocus();
    }

    Timer {
        id: deadline
        interval: 8000
        onTriggered: {
            const pending = root.request;
            root.request = null;
            if (pending) pending.abort();
            root.status = qsTr("JustWatch timed out. Open the website or try again.");
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Bigscreen.ButtonDelegate {
            id: search
            Layout.fillWidth: true
            text: qsTr("Search movies and TV on JustWatch")
            icon.name: "system-search"
            KeyNavigation.up: root.queryField
            KeyNavigation.down: root.showing ? offers : root.localResults
            KeyNavigation.right: region
            onClicked: root.searchTitles()
        }
        Controls.TextField {
            id: region
            Layout.preferredWidth: Kirigami.Units.gridUnit * 5
            text: settings.country
            maximumLength: 2
            horizontalAlignment: Text.AlignHCenter
            Accessible.name: qsTr("JustWatch country code")
            selectByMouse: true
            onActiveFocusChanged: if (activeFocus) selectAll()
            onTextEdited: root.reset()
            onAccepted: root.searchTitles()
            KeyNavigation.up: root.queryField
            KeyNavigation.down: root.showing ? offers : search
            KeyNavigation.backtab: search
        }
    }
    Controls.Label {
        visible: root.status.length > 0
        text: root.status
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
    }
    ListView {
        id: offers
        objectName: "justWatchOffers"
        visible: root.showing
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        model: root.rows
        keyNavigationEnabled: true
        highlightMoveDuration: 0
        Keys.onUpPressed: event => {
            if (currentIndex <= 0) search.forceActiveFocus();
            else decrementCurrentIndex();
            event.accepted = true;
        }
        function activate() {
            if (currentIndex >= 0 && currentIndex < count) root.launchRequested(root.rows[currentIndex].url, root.rows[currentIndex]);
        }
        Keys.onReturnPressed: activate()
        Keys.onEnterPressed: activate()
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Select) { activate(); event.accepted = true; }
        }
        delegate: Bigscreen.ButtonDelegate {
            required property int index
            required property var modelData
            width: ListView.view.width
            highlighted: ListView.isCurrentItem && offers.activeFocus
            textItem.textFormat: Text.PlainText
            descriptionItem.textFormat: Text.PlainText
            text: modelData.label
            description: modelData.detail
            onClicked: root.launchRequested(modelData.url, modelData)
        }
    }
}

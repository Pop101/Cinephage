import QtQuick
import QtTest
import "../files/desktop" as Desktop
import "../files/desktop/JustWatch.js" as JustWatch

TestCase {
    id: testCase
    name: "JustWatchSearch"
    width: 950
    height: 650
    visible: true
    when: windowShown

    Item { id: query }
    Desktop.JustWatchResults {
        id: picker
        anchors.fill: parent
        queryText: "Arrival"
        queryField: query
        localResults: query
    }
    SignalSpy { id: launch; target: picker; signalName: "launchRequested" }

    function test_offerActivation() {
        const url = "https://example.org/movies/arrival?edition=1&lang=en";
        const offer = {package: {clearName: "Example Video"}, monetizationType: "RENT",
                       retailPrice: "$3.99", standardWebURL: url};
        const response = {data: {popularTitles: {edges: [{node: {
            content: {title: "Arrival", originalReleaseYear: 2016, fullPath: "/us/movie/arrival"},
            offers: [offer, offer, Object.assign({}, offer, {standardWebURL: "file:///tmp/no"})]
        }}]}}};
        const rows = JustWatch.results(response);
        compare(rows.length, 2);
        compare(rows[0].label, "Arrival (2016)");
        verify(rows[0].detail.includes("$3.99"));
        compare(rows[1].url, "https://www.justwatch.com/us/movie/arrival");
        picker.showing = true;
        picker.rows = rows;
        const offers = findChild(picker, "justWatchOffers");
        offers.currentIndex = 0;
        offers.forceActiveFocus();
        keyClick(Qt.Key_Return);
        compare(launch.count, 1);
        compare(launch.signalArguments[0][0], url);
        compare(launch.signalArguments[0][1].source, "Example Video");
        picker.queryText = "Solaris";
        verify(!picker.showing);
        compare(picker.rows.length, 0);
    }

    function test_regionalFallback() {
        compare(JustWatch.webSearch("GB", "A & B?"), "https://www.justwatch.com/uk/search?q=A%20%26%20B%3F");
        compare(JustWatch.results({data: {popularTitles: {edges: []}}}).length, 0);
    }
}

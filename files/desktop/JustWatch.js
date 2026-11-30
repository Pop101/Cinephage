// JustWatch's website calls this endpoint for regional title offers.
const endpoint = "https://apis.justwatch.com/graphql";
const query = `query CinephageTitleSearch($country: Country!, $filter: TitleFilter!) {
    popularTitles(country: $country, filter: $filter, first: 6, sortBy: POPULAR) {
        edges { node { ... on MovieOrShowOrSeasonOrEpisode {
            content(country: $country, language: en) {
                title originalReleaseYear ... on MovieOrShowOrSeasonContent { fullPath }
            }
            offers(country: $country, platform: WEB) {
                monetizationType retailPrice(language: en) standardWebURL package { clearName }
            }
        } } }
    }
}`;

function webSearch(country, title) {
    const region = country === "GB" ? "uk" : country.toLowerCase();
    return "https://www.justwatch.com/" + region + "/search?q=" + encodeURIComponent(title);
}

function results(payload) {
    const edges = payload.data?.popularTitles?.edges;
    if (!Array.isArray(edges)) throw new Error("Missing search results");
    const rows = [];
    const labels = { FLATRATE: "Subscription", FREE: "Free", ADS: "Free with ads",
                     RENT: "Rent", BUY: "Buy", CINEMA: "Cinema" };
    for (const edge of edges) {
        const title = edge?.node?.content;
        if (!title?.title) continue;
        const name = title.originalReleaseYear ? title.title + " (" + title.originalReleaseYear + ")" : title.title;
        const seen = new Set();
        for (const offer of edge.node.offers ?? []) {
            const provider = offer.package?.clearName;
            const link = offer.standardWebURL;
            if (!provider || typeof link !== "string" || !/^https:\/\//i.test(link)) continue;
            const type = offer.monetizationType;
            const price = (type === "RENT" || type === "BUY") && offer.retailPrice ? " " + offer.retailPrice : "";
            const detail = provider + " · " + (labels[type] ?? type ?? "Watch") + price;
            if (seen.has(detail)) continue;
            seen.add(detail);
            rows.push({label: name, source: provider, detail: detail, url: link});
        }
        if (/^\/[a-z]{2}\/(?:[^/?#]+\/)+[^/?#]+/.test(title.fullPath ?? "")) {
            rows.push({label: name, source: "JustWatch", detail: seen.size ? "All offers on JustWatch" : "Check availability on JustWatch",
                       url: "https://www.justwatch.com" + title.fullPath});
        }
    }
    return rows;
}

// SPDX-License-Identifier: GPL-2.0-or-later
.pragma library

// Each XDG desktop entry belongs to one app shelf. Video players often also
// advertise Audio, while control panels can advertise the media they configure.
function categoryFor(categories) {
    if (categories.includes("Game")) return "games";
    if (categories.includes("Settings") || categories.includes("Accessibility")) return "applications";
    if (categories.includes("Video") || categories.includes("TV")) return "watch";
    if (categories.includes("Audio") || categories.includes("Music")) return "music";

    const general = ["Development", "Education", "Graphics", "Network", "Office", "Science", "System", "Utility"];
    if (general.some(category => categories.includes(category))) return "applications";
    return "other";
}

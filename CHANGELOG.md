# Changelog

## v1.6.2

### Fixed

*   **Ready for patch 12.1.7.** Blizzard's damage meter now hides spec icons in restricted content. The addon checks them before using them, so nothing errors and player names are no longer shortened on the basis of an icon it cannot read.
*   **No more tag on the wrong player in Blizzard's damage meter.** When a window's type is unknown, or a hidden spec icon means the addon cannot prove which row belongs to whom, that row now stays untagged instead of being matched by position.
*   **The auto-refresh no longer leaves Blizzard's damage meter switched off.** If turning the meter back on fails, the addon tries again, then stops the auto-refresh for the session and tells you in chat.
*   **The auto-refresh stays out of PvP matches**, as it already did in active keystones.
*   **A refresh left over from the previous fight is discarded** when the next fight starts.

### Changed

*   Less work per update in the Details! hook, which runs many times per second in a raid.
*   `/dilvl debug` shows how often the auto-refresh ran and whether it has been switched off for the session.
*   Interface versions for 12.1.7 and the 12.2.0 PTR.

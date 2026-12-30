# Changelog

## v1.6.3

### Fixed

*   **Your own item level no longer goes missing on the Details! bars.** Details! shows names without the realm, so when a player from another realm with the same name was still in the addon's cache, the addon could not tell the two apart and showed nothing, not even for you. Resetting the addon, reloading or relogging did not help. A player who is only in the cache can no longer block a player who is actually on screen. Two different players with the same name on screen at once still get no tag, so nobody is shown someone else's number. This applied to everyone on the bars, not only to your own character.

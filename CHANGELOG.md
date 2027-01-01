# 0.2.1

- **Card: the rotating story's transition is now checked.** `rotate_transition`
  only accepts `fade`, `slide` or `none`; anything else falls back to `fade`.
  Before this, the value was written into the card's markup as given, so a
  dashboard configuration copied from elsewhere could use it to add its own
  markup to the page.

# 0.2.0

- **New: Curator dashboard card.** Bundled with the integration and loaded on
  every dashboard automatically, so there is nothing to add under Resources.
  Five layouts (list, grid, feature, rotating story, headlines), image
  placement including headline-over-image, per-element toggles, clamped
  lines, time formats, fonts and colours, tap to open the article, feed
  status banners, and a full visual editor. See README "Dashboard card".
- The integration now depends on `frontend` to register the card.

# 0.1.2

- **Rejection reasons.** The sensor's new `rejection_reasons` attribute (and
  diagnostics) counts why stories were dropped: invented links, blocked
  pages, title mismatches, homepages, stale dates and more. Each rejection is
  logged with its URL at debug level, and a refresh that verifies nothing now
  says why in `last_error`.
- **Browser-style user agent.** Publishers that answer self-declared bots with
  403 or a challenge page no longer reject every story from those sources.

# 0.1.1

- **Fuller feeds.** The discovery prompt now asks the AI to run several
  distinct searches and return the full target, and Curator asks for five
  more stories than the feed shows so verification trims the surplus instead
  of the feed. Over-asked surplus is no longer counted as rejected.
- **New: Thorough discovery** per feed. One AI request per category (up to
  four), merged and de-duplicated; a failed group does not empty the feed.
  Off by default because each request counts against the daily limit.
- Brand icon and hassfest-compliant strings.

# 0.1.0

- First release.

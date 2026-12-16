# Curator for Home Assistant

Curator turns your interests into current, AI-curated feeds. Each feed is one
sensor whose attributes hold a structured list of verified stories with
display-ready images, for Home Assistant dashboards, templates, automations
and [Dashable](https://dashable.app) dashboards.

Everything is configured in the UI. No YAML, scripts or add-ons.

<p align="center"><img src="https://raw.githubusercontent.com/robot-one-software/ha-curator/main/docs/images/card-list.webp" alt="The Curator card showing an AI News feed in the list layout: article images, headlines, source and category chips, relative times and summaries" width="560"></p>

## How it works

1. An AI with live web search finds candidate stories for a feed.
2. Curator fetches every article itself and rejects anything it cannot verify:
   invented or dead links, homepages, off-topic pages, stories outside the
   time window, excluded sources and duplicates.
3. The article's own image is downloaded, validated, re-encoded and served
   from Home Assistant. If there is none, bundled category artwork is used.
4. The result is published to the feed sensor. If a refresh fails, the last
   good result stays in place and is marked stale.

## Your AI, your keys

Curator ships with no keys. You connect your own AI in Home Assistant, and you
can add several connections and choose one per feed.

| Connection | Where the key lives | Verification |
|---|---|---|
| Existing Home Assistant AI agent | In that agent's own integration; Curator never reads it | Article retrieval |
| Gemini API key | Home Assistant config-entry storage, masked and redacted from diagnostics | Article retrieval plus Google Search citations |

For the agent option, use a dedicated conversation agent with web search
enabled and Assist/device control turned off. Curator refuses agents that can
control your home.

AI usage may be billed by your provider. Each refresh is one AI request, and
each connection has a daily request limit. That limit is not a spending cap.

## Install

1. HACS → Integrations → menu → Custom repositories → add
   `https://github.com/robot-one-software/ha-curator` as an Integration.
2. Install **Curator** and restart Home Assistant.
3. Settings → Devices & services → Add integration → **Curator**.
4. Connect an AI, then use **Add feed** on the Curator page.

## Feeds

Each feed has a name, an AI connection, interests, region and language,
categories, preferred and excluded sources, a time horizon, a story limit
(1–20), a refresh interval, optional active hours and an image mode. Editing
or pausing a feed keeps its entity and cached data.

Curator asks the AI for a few more stories than the limit and trims after
verification, so a rejected link does not shorten the feed. **Thorough
discovery** goes further: one AI request per category (up to four), merged
and de-duplicated. Use it when an AI agent keeps returning only a handful of
stories; each request counts against the connection's daily limit.

Active hours are inclusive and run on the hour in Home Assistant's time zone:
08:00–20:00 hourly is 13 refreshes a day.

## Sensor

`sensor.curator_<feed name>` — state is the number of stories.

| Attribute | Meaning |
|---|---|
| `stories` | Ordered list of story objects |
| `headlines` | Headline strings in the same order |
| `status` | `ok`, `partial`, `refreshing`, `stale`, `error`, `paused` or `not_ready` |
| `last_updated`, `last_attempt`, `next_update` | ISO 8601 timestamps |
| `stale`, `last_error` | Set when the latest refresh failed |
| `story_count`, `image_count`, `article_image_count` | Counts |
| `discovered_count`, `rejected_count` | What the AI returned and what was dropped |
| `rejection_reasons` | Why stories were dropped, as `{reason: count}` (see below) |
| `feed_name`, `feed_id`, `ai_connection`, `schema_version`, `batch_id` | Identity |

Story fields: `id`, `headline`, `summary`, `source`, `url`, `published`,
`importance` (1–10), `category`, `breaking`, `verification`, `image_url`,
`image_fallback_url`, `image_alt`, `image_credit`, `image_type` (`article`,
`representative` or `none`), `image_search_query`, `image_local`,
`image_local_path`, `image_original_url`, `image_original_credit`,
`image_original_type`, `image_source_url`, `image_license`, and the
`image_fallback_*` provenance fields. Unknown values are `null`.

`stories` and `headlines` are excluded from Recorder history.

### Why stories are rejected

Every story the AI returns is checked against the real page before it is
shown. `rejection_reasons` counts the failures by cause:

| Reason | Meaning |
|---|---|
| `fetch_failed` | The page could not be fetched (network error, timeout, unexpected status) |
| `not_found` | 404 or 410: the URL does not exist, usually an invented link |
| `blocked` | 401, 403 or 429: a paywall, bot protection or rate limit |
| `not_html` | The URL is not a web page |
| `title_mismatch` | The page is real but is not about the headline (often a redirect to a section page) |
| `homepage` | The link points at a site's front page, not an article |
| `too_old` | Published before the feed's time window |
| `bad_date` | No usable publication date, or a date in the future |
| `no_date` | Strict dates is on and the page carries no publication date |
| `excluded_source`, `not_preferred_source` | The feed's source rules |
| `unsafe_url` | Not a public http(s) URL |
| `invalid_fields` | The AI's entry was missing a headline, source, URL or category |
| `duplicate` | Another kept story already covers it |

Many `not_found` or `title_mismatch` rejections mean the AI is inventing
links: check that its web search is really on. Many `blocked` rejections
mean the sources refuse automated readers; those outlets will rarely verify.
Many `too_old` rejections suggest a longer time window for that feed. Each
rejection is also logged with its URL at debug level:

```yaml
logger:
  logs:
    custom_components.curator: debug
```

Template example:

```jinja
{{ state_attr('sensor.curator_ai_news', 'stories') | map(attribute='headline') | list }}
```

Dashable users bind a collection widget to the sensor's `stories` attribute;
see [Curator in Dashable](#curator-in-dashable).

Each feed also has a **Refresh** button, and the `curator.refresh` action
refreshes selected feeds or all enabled feeds.

## Dashboard card

Curator ships its own dashboard card. It is served by the integration and
loaded on every dashboard automatically, so there is no resource to add:
open a dashboard, **Add card**, and pick **Curator**. The visual editor
covers every option below; the YAML is:

```yaml
type: custom:curator-card
entity: sensor.curator_local_news
layout: list
max_stories: 5
```

Layouts: `list` (image left or right of the text), `grid` (tiles, 1–6
columns), `feature` (one lead story with the image behind its headline, then
a compact list), `rotate` (one story at a time with a fade or slide) and
`headlines` (one line per story).

<table>
  <tr>
    <td align="center" width="50%"><img src="https://raw.githubusercontent.com/robot-one-software/ha-curator/main/docs/images/card-list.webp" alt="List layout" width="100%"><br><sub><code>layout: list</code></sub></td>
    <td align="center" width="50%"><img src="https://raw.githubusercontent.com/robot-one-software/ha-curator/main/docs/images/card-grid.webp" alt="Grid layout" width="100%"><br><sub><code>layout: grid</code></sub></td>
  </tr>
  <tr>
    <td align="center" valign="top"><img src="https://raw.githubusercontent.com/robot-one-software/ha-curator/main/docs/images/card-feature.webp" alt="Feature layout" width="100%"><br><sub><code>layout: feature</code></sub></td>
    <td align="center" valign="top"><img src="https://raw.githubusercontent.com/robot-one-software/ha-curator/main/docs/images/card-headlines.png" alt="Headlines layout" width="100%"><br><sub><code>layout: headlines</code></sub></td>
  </tr>
</table>

Every element in these shots is optional: images, the breaking chip, source,
category, time and summary can each be turned off, sized or recoloured.

| Option | Default | Meaning |
|---|---|---|
| `entity` | | A Curator feed sensor (required) |
| `layout` | `list` | `list`, `grid`, `feature`, `rotate` or `headlines` |
| `title` | feed name | Header title |
| `max_stories` | `6` | Stories to show (1–50) |
| `columns` | `2` | Grid columns (1–6) |
| `sort` | `importance` | `importance` (feed order) or `newest` |
| `categories` | all | Only stories in these categories |
| `show_header`, `show_updated`, `show_status` | `true` | Header, "Updated 5 minutes ago", and the stale/error/paused banner |
| `show_images` | `true` | Article image, falling back to the category artwork, then a placeholder |
| `image_position` | `left` | `left`, `right`, `top`, `background` (headline over the image) or `none` |
| `image_aspect` | `16:9` | `16:9`, `4:3`, `3:2`, `1:1` or `auto` |
| `image_fit` | `cover` | `cover` (crop to fill) or `contain` |
| `image_width` | `120` | Width in px of side images |
| `image_radius` | `8` | Image corner radius in px |
| `show_headline`, `show_summary`, `show_source`, `show_category`, `show_published`, `show_breaking` | `true` | Each text element |
| `show_rank` | `false` | Number the stories |
| `divider` | `true` | Line between list stories |
| `time_format` | `relative` | `relative`, `time`, `date` or `datetime` |
| `headline_size` | `medium` | `small`, `medium`, `large` or `xlarge` |
| `headline_lines`, `summary_lines` | `2`, `3` | Clamp lines before an ellipsis |
| `headline_font` | theme | CSS `font-family` for headlines |
| `dense` | `false` | Tighter padding |
| `rotate_interval` | `10` | Seconds per story (`rotate`) |
| `rotate_transition` | `fade` | `fade`, `slide` or `none` |
| `pause_on_hover`, `show_dots` | `true` | Rotation behaviour |
| `tap_action` | `url` | `url` opens the article, `more-info` shows the sensor, `none` |
| `accent_color`, `background`, `text_color` | theme | CSS colours for chips and dots, the card, and text |
| `empty_text` | `No stories yet` | Shown when the feed has no stories |

For deeper styling the card exposes CSS variables that card-mod or a theme
can set: `--curator-accent`, `--curator-background`, `--curator-text-color`,
`--curator-headline-font`, `--curator-headline-size`,
`--curator-summary-size`, `--curator-image-radius`, `--curator-pad` and
`--curator-gap`.

## Curator in Dashable

[Dashable](https://dashable.app) is a drag-and-drop dashboard builder for
Home Assistant: design touch dashboards in a web editor, then run them on any
screen, in the browser or inside Home Assistant through the
[Dashable panel](https://github.com/robot-one-software/dashable-ha-panel).
Curator was built with Dashable in mind, which is why every feed is a plain
sensor with a structured `stories` list rather than something only the
bundled card can read.

In Dashable you do not need the card. Add a **Collection** widget, point it
at the feed sensor and its `stories` attribute, and pick a starter layout
(headline card, compact row or hero picture); it binds itself to `headline`,
`summary`, `image_url`, `source`, `published` and `category`. From there the
layout is yours. The template is built from ordinary Dashable widgets, so
fonts, colours, conditional styling (a red headline when `breaking` is
true) and actions all work, and the collection can run as rotating cards, a
row of slides, a scrolling ticker, a stacked feed or a paged grid. Filters,
sorting and limits are built in, so one feed can drive several widgets at
once: breaking stories on a wall display, the top three in a sidebar, one
category on its own screen.

Feeds refresh on their own schedule in Home Assistant, so a Dashable screen
keeps showing fresh, verified stories with nothing else to run.

- Learn more and sign up: <https://dashable.app>
- Web editor: <https://my.dashable.app>

## Images and privacy

Images are stored in `<config>/www/curator` and served at `/local/curator/…`.
Files under `/local` can be read by anyone who has the URL, so only images are
stored there. Choose **No images** if you do not want that. Category artwork is
labelled `representative` and is never presented as a photo of the event.

Image links use your external or Nabu Casa URL when available, otherwise the
internal URL; you can override the base URL in the integration options.

Only the feed settings you enter are sent to the AI. Entity states, your
address and other Home Assistant data are never sent.

## Development

```sh
pip install -r requirements_test.txt
pytest -q
python scripts/gen_assets.py   # regenerate category artwork
```
